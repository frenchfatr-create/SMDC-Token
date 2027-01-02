import asyncio
import hashlib
import hmac
import json
import math
import time
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qsl

from aiohttp import web
from aiogram.exceptions import TelegramAPIError

from config import (ADMIN_IDS, BOT_TOKEN, PUBLIC_CHANNEL, SUPPORT_URL,
                    SELL_COOLDOWN_SECONDS)
from core.constants import KIND_NAMES
from core.gifts import setup_gifts
from core.market import ListingError, moderate, notify_admins, sell_listing
from core.utils import format_prices, make_post_link
from core.uploads import setup_uploads
from core.web_media import BOT, SLOTS, USER, AD_ID, get_media, upload
from db.ads import create_ad, get_ad
from db.blocks import is_blocked
from db.catalog import catalog, CURRENCIES, SORTS
from db.favorites import toggle_favorite
from db.logs import write_log
from db.stats import get_profile, get_stats
from db.users import save_user
from middlewares.subscription import check_subscriptions

SUBMISSIONS = web.AppKey("submissions", dict)


def verify_telegram_data(init_data):
    if not init_data or not BOT_TOKEN:
        return None

    try:
        values = dict(
            parse_qsl(init_data, keep_blank_values=True)
        )

        received_hash = values.pop("hash", None)

        if not received_hash:
            return None

        auth_date = int(values.get("auth_date", "0"))

        if time.time() - auth_date > 86400:
            return None

        if auth_date > time.time() + 60:
            return None

        data_check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(values.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            BOT_TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated_hash = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(
            calculated_hash,
            received_hash
        ):
            return None

        user = json.loads(values.get("user", "{}"))

        if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
            return None

        return user

    except (ValueError, TypeError, json.JSONDecodeError):
        return None


@web.middleware
async def telegram_auth(request, handler):
    if not request.path.startswith("/api/"):
        return await handler(request)
    try:
        user = verify_telegram_data(request.headers.get("X-Telegram-Init-Data", ""))
        if not user:
            raise ListingError("Открой Mini App заново через Telegram", 401)
        request[USER] = user
        if request.path.startswith("/api/admin/") and request.path != "/api/admin/status":
            if user["id"] not in ADMIN_IDS:
                raise ListingError("Нет доступа", 403)
        if "listing_id" in request.match_info:
            request[AD_ID] = int(request.match_info["listing_id"])
        response = await handler(request)
    except ListingError as exc:
        response = web.json_response({"error": str(exc)}, status=exc.status)
    except (ValueError, TypeError, OverflowError):
        response = web.json_response({"error": "Проверь данные запроса"}, status=400)
    except web.HTTPRequestEntityTooLarge:
        response = web.json_response({"error": "Слишком большой файл"}, status=413)
    response.headers["Cache-Control"] = "private, no-store"
    return response


async def admin_status(request):
    uid = request[USER]["id"]
    return web.json_response({"is_admin": uid in ADMIN_IDS, "telegram_id": uid})


async def profile(request):
    user = request[USER]
    uid = user["id"]
    # Telegram names can contain blank Hangul fillers rendered as boxes on iOS.
    fillers = str.maketrans("", "", "\u115f\u1160\u3164\uffa0\u2800")
    parts = (user.get("first_name"), user.get("last_name"))
    name = " ".join(filter(None, ((part or "").translate(fillers).strip() for part in parts)))
    return web.json_response({
        **await get_profile(uid), "name": name or user.get("username") or "Участник SMDC",
        "telegram_id": uid, "username": user.get("username"), "is_admin": uid in ADMIN_IDS,
        "support": SUPPORT_URL, "photo_url": user.get("photo_url"),
    })


async def current_avatar(bot, uid):
    # The chat photo is the current one. Some private chats expose only
    # getUserProfilePhotos, so try that separately if the first lookup fails.
    failed = False
    try:
        chat = await bot.get_chat(chat_id=uid)
        if chat.photo:
            return await bot.download(chat.photo.small_file_id)
    except (TelegramAPIError, OSError):
        failed = True

    photos = await bot.get_user_profile_photos(user_id=uid, limit=1)
    if photos.photos and photos.photos[0]:
        thumbnail = min(photos.photos[0], key=lambda photo: photo.width)
        return await bot.download(thumbnail.file_id)
    if failed:
        raise ListingError("Не удалось проверить фото в Telegram", 503)
    return None


async def profile_photo(request):
    """Resolve the current avatar only for the authenticated Telegram user."""
    try:
        async with asyncio.timeout(8), request.app[SLOTS]:
            image = await current_avatar(request.app[BOT], request[USER]["id"])
    except (TimeoutError, TelegramAPIError, OSError) as exc:
        raise ListingError("Telegram не ответил. Попробуй обновить фото ещё раз.", 503) from exc
    if image is None:
        return web.Response(status=204)
    return web.Response(body=image.getvalue(), content_type="image/jpeg",
                        headers={"X-Content-Type-Options": "nosniff"})


def serialize(ad, uid):
    stars = ad["payment"] == "stars"
    media = json.loads(ad["media_json"])
    item = {
        "id": ad["id"], "number": ad["product_number"], "title": ad["game"],
        "username": ad["username"], "kind": ad["kind"], "description": ad["description"],
        "tokens": ad["tokens"], "price_label": format_prices(ad),
        "price": ad["price_stars"] if stars else ad["price"],
        "currency": "⭐" if stars else ad["currency"], "stars": ad["price_stars"],
        "status": ad["status"], "created_at": int(datetime.fromisoformat(ad["created_at"]).timestamp()),
        "rating": ad["seller_rating"], "favorite": bool(ad["favorite"]),
        "mine": ad["user_id"] == uid,
        "media": [m["type"] for m in media],
        "video_cover": bool(media and media[0]["type"] == "video" and media[0].get("thumb")),
        "link": make_post_link(PUBLIC_CHANNEL, ad["published_message_id"])
                if ad["published_message_id"] else None,
    }
    if uid in ADMIN_IDS or item["mine"]:
        item.update(user_id=ad["user_id"], review_note=ad["review_note"], contact=ad["contact"])
    return item


def price_bound(raw):
    if not raw:
        return None
    value = float(raw)
    if not 0 <= value <= 100_000_000:
        raise ListingError("Проверь диапазон цен", 400)
    return value


async def listings(request):
    uid = request[USER]["id"]
    q = request.query
    scope = {"/api/my-listings": "mine", "/api/admin/queue": "queue",
             "/api/favorites": "favorites"}.get(request.path, "public")
    kind, sort = q.get("kind", ""), q.get("sort", "new")
    text, currency = q.get("q", "").strip(), q.get("currency", "")
    limit, offset = int(q.get("limit", 12)), int(q.get("offset", 0))
    low, high = price_bound(q.get("min")), price_bound(q.get("max"))
    if (kind and kind not in KIND_NAMES or sort not in SORTS or len(text) > 100 or
            currency and currency not in CURRENCIES or not 1 <= limit <= 50 or
            not 0 <= offset <= 10_000_000):
        raise ListingError("Проверь параметры поиска", 400)
    if (low is not None or high is not None) and not currency:
        raise ListingError("Выбери валюту для фильтра по цене", 400)
    if low is not None and high is not None and low > high:
        raise ListingError("Минимальная цена выше максимальной", 400)
    rows, total = await catalog(uid, scope=scope, kind=kind, search=text,
                                currency=currency, sort=sort, minimum=low, maximum=high,
                                limit=limit, offset=offset)
    return web.json_response([serialize(row, uid) for row in rows],
                             headers={"X-Total-Count": str(total)})


def fields(data, user):
    title = data.get("title", "")
    description = data.get("description", "")
    kind = data.get("kind", "account")
    currency = data.get("currency", "₽")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise ListingError("Название должно содержать от 1 до 80 символов", 400)
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 2000:
        raise ListingError("Добавь описание до 2000 символов", 400)
    if currency not in CURRENCIES or kind not in KIND_NAMES:
        raise ListingError("Проверь категорию и валюту", 400)
    price = float(str(data.get("price", "")).replace(",", "."))
    if not 0.01 <= price <= 10_000_000 or price != round(price, 2):
        raise ListingError("Проверь цену. Допустимо до двух знаков после запятой", 400)
    if currency == "₽" and price < 50:
        raise ListingError("Минимальная цена — 50 ₽", 400)
    if currency == "⭐" and not price.is_integer():
        raise ListingError("Укажи целое число Stars", 400)
    tokens = int(str(data.get("tokens", 0))) if kind == "currency" else 0
    if kind == "currency" and not 1 <= tokens <= 7500:
        raise ListingError("Укажи от 1 до 7500 токенов", 400)
    contact = data.get("contact") or ("@" + user["username"] if user.get("username") else "")
    if not isinstance(contact, str) or not 1 <= len(contact.strip()) <= 100:
        raise ListingError("Добавь контакт для связи", 400)
    return {
        "game": title.strip(), "description": description.strip(), "kind": kind,
        "contact": contact.strip(), "tokens": tokens,
        "currency": currency if currency != "⭐" else "₽",
        "price": price if currency != "⭐" else 0,
        "price_stars": int(price) if currency == "⭐" else 0,
        "payment": {"⭐": "stars", "₽": "card"}.get(currency, "external"),
    }


async def read_json(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise ListingError("Нужен JSON-объект", 400)
    return body


async def check_seller(app, uid):
    if not ADMIN_IDS:
        raise ListingError("Модерация пока не настроена", 503)
    if await is_blocked(uid):
        raise ListingError("Вам запрещено выставлять товары", 403)
    recent = app[SUBMISSIONS]
    now = time.monotonic()
    for key in list(recent):
        if recent[key] <= now:
            del recent[key]
    if uid in recent:
        raise ListingError("Подожди перед следующей заявкой", 429)
    if uid not in ADMIN_IDS and not await check_subscriptions(app[BOT], uid):
        raise ListingError("Проверь подписки на каналы в боте через /start", 403)


async def save_listing(app, user, ad):
    uid = user["id"]
    await save_user(SimpleNamespace(id=uid, username=user.get("username"),
                                    first_name=user.get("first_name")))
    ad_id = await create_ad(ad, uid, user.get("username"))
    if SELL_COOLDOWN_SECONDS > 0:
        app[SUBMISSIONS][uid] = time.monotonic() + SELL_COOLDOWN_SECONDS
    row = await get_ad(ad_id)
    await notify_admins(app[BOT], row)
    await write_log(app[BOT], uid, "SELL_SUBMIT", f"Mini App #{ad_id}")
    return {"success": True, "id": ad_id, "number": row["product_number"], "status": "pending"}


async def create_listing(request):
    user = request[USER]
    uid = user["id"]
    await check_seller(request.app, uid)
    recent = request.app[SUBMISSIONS]
    if uid in recent:
        raise ListingError("Подожди перед следующей заявкой", 429)
    recent[uid] = math.inf
    try:
        if request.content_type == "multipart/form-data":
            data = await request.post()
            files = [f for f in data.getall("media", []) if getattr(f, "filename", None)]
        else:
            data, files = await read_json(request), []
        ad = fields(data, user)
        ad["media"] = await upload(request.app[BOT], uid, files)
        return web.json_response(await save_listing(request.app, user, ad))
    finally:
        if recent.get(uid) == math.inf:
            recent.pop(uid, None)


async def published_ad(request):
    ad = await get_ad(request[AD_ID])
    if not ad or ad["status"] != "published":
        raise ListingError("Товар больше не продаётся", 404)
    return ad


async def contact(request):
    ad = await published_ad(request)
    return web.json_response({"contact": ad["contact"]})


async def favorite(request):
    ad = await published_ad(request)
    return web.json_response({"favorite": await toggle_favorite(request[USER]["id"], ad["id"])})


async def sold(request):
    await sell_listing(request.app[BOT], request[USER]["id"], request[AD_ID])
    return web.json_response({"success": True})


async def admin_stats(request):
    return web.json_response(await get_stats())


async def moderate_listing(request):
    data = await read_json(request)
    decision = data.get("status")
    note = data.get("note", "")
    if decision not in ("approved", "rejected") or not isinstance(note, str) or len(note) > 200:
        raise ListingError("Проверь решение и причину", 400)
    await moderate(request.app[BOT], request[USER]["id"], request[AD_ID],
                   approve=decision == "approved", note=note.strip() if decision == "rejected" else "")
    return web.json_response({"success": True, "status": decision})


def setup_api(app, bot):
    app[BOT] = bot
    app[SLOTS] = asyncio.Semaphore(4)
    app[SUBMISSIONS] = {}
    app.middlewares.append(telegram_auth)
    setup_gifts(app)
    setup_uploads(app, parse_fields=fields, check_seller=check_seller, save_listing=save_listing)
    item = r"/api/listings/{listing_id:[0-9]{1,18}}"
    app.add_routes([
        web.get("/api/profile", profile),
        web.get("/api/profile/photo", profile_photo),
        web.get("/api/listings", listings),
        web.get("/api/my-listings", listings),
        web.get("/api/favorites", listings),
        web.post("/api/listings", create_listing),
        web.get(item + "/contact", contact),
        web.get(item + "/media/{index:[0-2]}", get_media),
        web.post(item + "/favorite", favorite),
        web.post(item + "/sold", sold),
        web.get("/api/admin/status", admin_status),
        web.get("/api/admin/stats", admin_stats),
        web.get("/api/admin/queue", listings),
        web.post(r"/api/admin/listings/{listing_id:[0-9]{1,18}}/moderate", moderate_listing),
    ])
