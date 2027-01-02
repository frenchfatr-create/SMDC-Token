"""Common listing actions for both transports."""
import json
import logging
from html import escape

from aiogram.types import InputMediaPhoto, InputMediaVideo

from config import ADMIN_IDS, PUBLIC_CHANNEL
from core.channel import edit_ad_channel_post
from core.utils import channel_post_text, make_post_link, moderation_text
from core.watermark import process_photo_with_watermark, process_video_with_watermark
from db.ads import claim_pending, get_ad, mark_sold, set_published, set_status
from db.blocks import is_blocked
from db.logs import write_log
from db.users import get_user_rating
from keyboards.admin import admin_kb


class ListingError(Exception):
    def __init__(self, message, status=409):
        self.status = status
        super().__init__(message)


def video_item(video):
    item = {"type": "video", "file_id": video.file_id}
    if video.thumbnail:
        item["thumb"] = video.thumbnail.file_id
    return item


async def send_album(bot, chat_id, album, caption=None):
    """Send all attachments together, preserving their order and one caption."""
    if not album:
        return []
    if len(album) == 1:
        item = album[0]
        if isinstance(item, InputMediaVideo):
            return [await bot.send_video(chat_id, item.media, caption=caption,
                                         supports_streaming=True, request_timeout=180)]
        return [await bot.send_photo(chat_id, item.media, caption=caption)]
    if caption:
        album[0] = album[0].model_copy(update={"caption": caption})
    return await bot.send_media_group(chat_id, media=album, request_timeout=180)


async def send_for_review(bot, admin_id, ad):
    media = json.loads(ad["media_json"])
    album = [InputMediaPhoto(media=item["file_id"]) if item["type"] == "photo"
             else InputMediaVideo(media=item["file_id"]) for item in media]
    await send_album(bot, admin_id, album)
    # Telegram's sendMediaGroup has no reply_markup argument.
    await bot.send_message(admin_id, moderation_text(ad, len(media)),
                           reply_markup=admin_kb(ad["id"]))


async def notify_admins(bot, ad):
    for admin in ADMIN_IDS:
        try:
            await send_for_review(bot, admin, ad)
        except Exception:
            # A notification failure must not lose the queue item.
            logging.exception("Cannot notify moderator %s", admin)


async def publish(bot, ad):
    rating, _ = await get_user_rating(ad["user_id"])
    caption = channel_post_text(ad, rating)
    album = []
    for item in json.loads(ad["media_json"]):
        if item["type"] == "photo":
            photo = await process_photo_with_watermark(bot, item["file_id"])
            album.append(InputMediaPhoto(media=photo))
        else:
            video = await process_video_with_watermark(bot, item["file_id"])
            album.append(InputMediaVideo(media=video))
    if not album:
        sent = await bot.send_message(PUBLIC_CHANNEL, caption)
    else:
        sent = (await send_album(bot, PUBLIC_CHANNEL, album, caption))[0]
    return sent.message_id


async def moderate(bot, admin_id, ad_id, *, approve, note=""):
    if admin_id not in ADMIN_IDS:
        raise ListingError("Нет доступа", 403)
    ad = await get_ad(ad_id)
    if not ad or ad["status"] != "pending":
        raise ListingError("Заявка уже обработана или недоступна")
    if approve and await is_blocked(ad["user_id"]):
        raise ListingError("Продавец заблокирован")
    if not await claim_pending(ad_id, reject=not approve, note=note, admin_id=admin_id):
        raise ListingError("Заявку уже обработал другой администратор")

    link = None
    if approve:
        try:
            message_id = await publish(bot, ad) if PUBLIC_CHANNEL else None
        except Exception as exc:
            logging.exception("Publication failed for ad %s", ad_id)
            await set_status(ad_id, "pending")
            raise ListingError("Не удалось опубликовать в канале. Заявка осталась в очереди.", 502) from exc
        await set_published(ad_id, message_id)
        if message_id:
            link = make_post_link(PUBLIC_CHANNEL, message_id)
    result = "опубликован" if approve else "отклонён"
    text = f"Товар #{ad['product_number']} {result}."
    if link:
        text += f'\n<a href="{escape(link)}">Открыть пост</a>'
    if note:
        text += "\nПричина: " + escape(note)
    await write_log(bot, admin_id, "APPROVE" if approve else "REJECT", f"Товар #{ad['product_number']}")
    if bot and ad["user_id"]:
        try:
            await bot.send_message(ad["user_id"], text)
        except Exception:
            logging.warning("Seller unavailable for ad %s", ad_id)
    return text


async def sell_listing(bot, user_id, ad_id):
    ad = await get_ad(ad_id)
    if not ad or (user_id != ad["user_id"] and user_id not in ADMIN_IDS):
        raise ListingError("Нет доступа к товару", 403)
    if not await mark_sold(ad_id):
        raise ListingError("Товар уже не продаётся")
    await edit_ad_channel_post(bot, ad, "🔴 ПРОДАН")
    await write_log(bot, user_id, "PRODUCT_SOLD", f"Товар #{ad['product_number']}")
    return ad["product_number"]
