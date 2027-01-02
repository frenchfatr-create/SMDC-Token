"""Private Telegram file transport. The browser never receives a bot file URL."""
import asyncio
import json

from aiohttp import web
from aiogram.types import BufferedInputFile, InputMediaPhoto, InputMediaVideo

from config import ADMIN_IDS
from core.market import ListingError, send_album, video_item
from core.video import MAX_PLAYBACK
from db.ads import get_ad

MAX_FILE = 5 * 1024 * 1024
BOT = web.AppKey("bot", object)
# aiohttp 3.11 uses strings, recent releases also support typed request keys.
USER = web.RequestKey("tg_user", dict) if hasattr(web, "RequestKey") else "tg_user"
AD_ID = web.RequestKey("ad_id", int) if hasattr(web, "RequestKey") else "ad_id"
SLOTS = web.AppKey("download_slots", asyncio.Semaphore)
FORMATS = {"image/jpeg": "jpg", "image/png": "png", "video/mp4": "mp4"}


async def upload(bot, uid, files):
    if len(files) > 3:
        raise ListingError("Можно добавить до трёх файлов", 400)
    uploads = []
    for field in files:
        if not isinstance(field, web.FileField) or field.content_type not in FORMATS:
            raise ListingError("Поддерживаются JPEG, PNG и видео MP4", 400)
        data = field.file.read(MAX_FILE+1)
        if not 0 < len(data) <= MAX_FILE:
            raise ListingError("Каждый файл должен быть от 1 байта до 5 МБ", 400)
        ext = FORMATS[field.content_type]
        uploads.append((ext, BufferedInputFile(data, filename="listing." + ext)))

    return await send_assets(bot, uid, [(file, ext == "mp4") for ext, file in uploads])


async def send_assets(bot, uid, files):
    album = [InputMediaVideo(media=file, supports_streaming=True) if video
             else InputMediaPhoto(media=file) for file, video in files]
    try:
        messages = await send_album(bot, uid, album, "Предпросмотр из SMDC Market")
        return [
            video_item(sent.video) if video else {
                "type": "photo", "file_id": sent.photo[-1].file_id,
                "thumb": sent.photo[min(1, len(sent.photo)-1)].file_id,
            }
            for sent, (_, video) in zip(messages, files, strict=True)
        ]
    except Exception as exc:
        raise ListingError("Telegram не принял файл. Запусти бота через /start и проверь формат.", 502) from exc


async def video_stream(bot, path, slots):
    async with slots:
        url = bot.session.api.file_url(bot.token, path)
        # Never expose the private Telegram file URL to the browser or logs.
        try:
            async for chunk in bot.session.stream_content(
                url=url, timeout=120, chunk_size=65536, raise_for_status=True
            ):
                yield chunk
        except Exception:
            raise ConnectionError("Video transfer interrupted") from None


async def get_media(request):
    ad = await get_ad(request[AD_ID])
    uid = request[USER]["id"]
    if not ad or (ad["status"] != "published" and uid != ad["user_id"] and uid not in ADMIN_IDS):
        raise ListingError("Вложение недоступно", 404)
    media = json.loads(ad["media_json"])
    index = int(request.match_info["index"])
    if index >= len(media):
        raise ListingError("Нет такого вложения", 404)
    item = media[index]
    bot = request.app[BOT]
    thumb = request.query.get("thumb") == "1"
    video = item["type"] == "video"
    if thumb and video and not item.get("thumb"):
        return web.Response(status=204)
    file_id = (item.get("thumb") if thumb else None) or item["file_id"]
    headers = {"X-Content-Type-Options": "nosniff"}
    try:
        async with request.app[SLOTS]:
            file = await bot.get_file(file_id)
            if not file.file_path or not file.file_size or file.file_size > MAX_PLAYBACK:
                raise ListingError("Файл доступен в самом боте", 413)
            if video and not thumb and not bot.session.api.is_local:
                headers["Content-Length"] = str(file.file_size)
                headers["X-Accel-Buffering"] = "no"
                return web.Response(
                    body=video_stream(bot, file.file_path, request.app[SLOTS]),
                    content_type="video/mp4", headers=headers,
                )
            data = await bot.download_file(file.file_path)
    except ListingError:
        raise
    except Exception as exc:
        raise ListingError("Не удалось загрузить файл из Telegram", 502) from exc
    return web.Response(body=data.getvalue(),
                        content_type="video/mp4" if video and not thumb else "image/jpeg",
                        headers=headers)
