"""Private Telegram file transport. The browser never receives a bot file URL."""
import asyncio
import json

from aiohttp import web
from aiogram.types import BufferedInputFile

from config import ADMIN_IDS
from core.market import ListingError
from db.ads import get_ad

MAX_FILE = 5 * 1024 * 1024
MAX_DOWNLOAD = 20 * 1024 * 1024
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

    media = []
    try:
        # Store only Telegram file ids, exactly like a listing sent via /sell.
        for ext, file in uploads:
            caption = "Предпросмотр вложения из SMDC Market"
            if ext == "mp4":
                sent = await bot.send_video(uid, file, caption=caption)
                media.append({"type": "video", "file_id": sent.video.file_id})
            else:
                sent = await bot.send_photo(uid, file, caption=caption)
                media.append({"type": "photo", "file_id": sent.photo[-1].file_id,
                              "thumb": sent.photo[min(1, len(sent.photo)-1)].file_id})
    except Exception as exc:
        raise ListingError("Telegram не принял файл. Запусти бота через /start и проверь формат.", 502) from exc
    return media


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
    file_id = item["file_id"]
    if request.query.get("thumb") == "1" and item["type"] == "photo":
        file_id = item.get("thumb") or file_id
    try:
        async with request.app[SLOTS]:
            file = await bot.get_file(file_id)
            if not file.file_path or not file.file_size or file.file_size > MAX_DOWNLOAD:
                raise ListingError("Файл доступен в самом боте", 413)
            data = await bot.download_file(file.file_path)
    except ListingError:
        raise
    except Exception as exc:
        raise ListingError("Не удалось загрузить файл из Telegram", 502) from exc
    return web.Response(body=data.getvalue(),
                        content_type="video/mp4" if item["type"] == "video" else "image/jpeg",
                        headers={"X-Content-Type-Options": "nosniff"})
