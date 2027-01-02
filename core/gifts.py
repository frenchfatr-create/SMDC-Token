"""Read-only lookup of a Telegram collectible. Isolated from listings and orders."""
import asyncio
import base64
import re
from collections import OrderedDict
from time import monotonic

from aiohttp import web
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter

from core.market import ListingError
from core.web_media import BOT, USER

NAME = re.compile(r"[A-Za-z][A-Za-z0-9]{0,62}-([1-9][0-9]{0,9})")


def attributes(part):
    return {"name": part.name, "per_mille": part.rarity_per_mille,
            "rarity": getattr(part, "rarity", None)}


async def preview(bot, sticker):
    """Provide a small local fallback if the public illustration is unavailable."""
    photo = sticker.thumbnail
    if not photo or (photo.file_size or 0) > 65536:
        return None
    try:
        async with asyncio.timeout(3):
            data = (await bot.download(photo.file_id)).getvalue()
    except (TimeoutError, TelegramAPIError, OSError):
        return None
    if len(data) > 65536:
        return None
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    else:
        return None
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")


async def lookup(bot, name):
    try:
        async with asyncio.timeout(8):
            gift = await bot.get_unique_gift(name=name)
    except TelegramBadRequest as exc:
        raise ListingError("Подарок не найден. Проверь коллекцию и номер.", 404) from exc
    except TelegramRetryAfter as exc:
        raise ListingError("Telegram просит немного подождать. Повтори попытку позже.", 429) from exc
    except (TelegramAPIError, TimeoutError, OSError) as exc:
        raise ListingError("Telegram временно недоступен. Попробуй ещё раз.", 503) from exc

    if gift.name.lower() != name.lower():
        raise ListingError("Telegram вернул другой подарок. Проверь номер.", 502)
    colors = gift.backdrop.colors
    return {
        "title": gift.base_name, "number": gift.number,
        "model": attributes(gift.model), "backdrop": attributes(gift.backdrop),
        "symbol": attributes(gift.symbol), "burned": bool(gift.is_burned),
        "center": f"#{colors.center_color:06x}", "edge": f"#{colors.edge_color:06x}",
        "thumbnail": await preview(bot, gift.model.sticker),
    }


def setup_gifts(app):
    # Bound memory and calls to Telegram independently of the market's upload slots.
    cache = OrderedDict()
    recent = OrderedDict()
    slots = asyncio.Semaphore(3)

    async def detail(request):
        name = request.match_info["name"]
        match = NAME.fullmatch(name)
        if not match or int(match[1]) > 2_147_483_647:
            raise ListingError("Проверь название и номер подарка.", 400)
        key, uid, now = name.lower(), request[USER]["id"], monotonic()
        if key in cache and cache[key][0] > now:
            return web.json_response(cache[key][1])
        if now - recent.get(uid, -1) < 0.6 or slots.locked():
            raise ListingError("Слишком много запросов. Повтори через пару секунд.", 429)
        recent[uid] = now
        recent.move_to_end(uid)
        if len(recent) > 1024:
            recent.popitem(last=False)
        async with slots:
            card = await lookup(request.app[BOT], name)
        cache[key] = (now + 600, card)
        cache.move_to_end(key)
        if len(cache) > 128:
            cache.popitem(last=False)
        return web.json_response(card)

    app.router.add_get("/api/gifts/{name}", detail)
