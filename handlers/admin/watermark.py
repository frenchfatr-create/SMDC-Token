import asyncio

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from PIL import Image

from config import ADMIN_IDS
from core.watermark import KEYS, download, logo, watermark_status
from db.settings import set_setting
from keyboards.admin import watermark_kb
from states.forms import AdminWatermark

router = Router()
TITLES = {"photo": "Фото", "video": "Видео"}
CANCEL = InlineKeyboardMarkup(inline_keyboard=[[
    InlineKeyboardButton(text="Отмена", callback_data="admin_watermark")
]])


async def menu():
    return (
        "Водяные знаки для новых публикаций в канале\n"
        f"{await watermark_status()}\n\n"
        "Фото — по центру, непрозрачность 77,5%.\n"
        "Видео — справа внизу, без дополнительной прозрачности."
    )


@router.callback_query(F.data.in_({"admin_watermark", "watermark_set", "watermark_delete",
                                   "wm_set_photo", "wm_set_video", "wm_delete_photo", "wm_delete_video"}))
async def admin_watermark(callback, state):
    if callback.from_user.id not in ADMIN_IDS:
        return await callback.answer("Нет доступа", show_alert=True)
    await state.clear()
    await callback.answer()
    if callback.data.startswith("wm_set_"):
        kind = callback.data.split("_")[-1]
        await state.set_state(AdminWatermark.photo)
        await state.update_data(watermark_kind=kind)
        return await callback.message.edit_text(
            TITLES[kind] + " · Отправьте один стикер, один кастомный эмодзи Telegram "
            "или изображение PNG, WEBP, JPG. Для анимации используется статичная миниатюра, "
            "если она доступна. Для прозрачного фона лучше PNG или статичный стикер.",
            reply_markup=CANCEL)
    if callback.data.startswith("wm_delete_"):
        await set_setting(KEYS[callback.data.split("_")[-1]], "")
    await callback.message.edit_text(await menu(), reply_markup=watermark_kb())


async def select_logo(message):
    if message.photo:
        return message.photo[-1], False
    if message.document and message.document.mime_type in {"image/png", "image/jpeg", "image/webp"}:
        return message.document, False
    sticker = message.sticker
    if not sticker:
        entities = [e for e in message.entities or [] if e.type == "custom_emoji"]
        if len(entities) != 1:
            return None, False
        stickers = await message.bot.get_custom_emoji_stickers(
            custom_emoji_ids=[entities[0].custom_emoji_id])
        if not stickers:
            return None, False
        sticker = stickers[0]
    if sticker.is_animated or sticker.is_video:
        return sticker.thumbnail, True
    return sticker, False


@router.message(AdminWatermark.photo)
async def save_watermark(message, state):
    if not message.from_user or message.from_user.id not in ADMIN_IDS:
        return await state.clear()
    kind = (await state.get_data()).get("watermark_kind")
    if kind not in KEYS:
        await state.clear()
        return await message.answer(await menu(), reply_markup=watermark_kb())
    try:
        asset, thumbnail = await select_logo(message)
        if not asset or (asset.file_size or 0) > 5 * 1024 * 1024:
            raise ValueError
        data = await download(message.bot, asset.file_id)
        await asyncio.to_thread(logo, data)
    except (ValueError, OSError, TelegramAPIError, Image.DecompressionBombError):
        return await message.answer(
            "Не удалось прочитать знак. Пришлите статичный стикер, кастомный эмодзи "
            "или изображение до 5 МБ. Прежний знак сохранён.", reply_markup=CANCEL)
    await set_setting(KEYS[kind], asset.file_id)
    await state.clear()
    result = "сохранена статичная миниатюра" if thumbnail else "знак сохранён"
    await message.answer(f"{TITLES[kind]} — {result}.\n\n" + await menu(), reply_markup=watermark_kb())
