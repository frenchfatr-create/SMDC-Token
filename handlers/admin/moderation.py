from aiogram import F, Router
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import ADMIN_IDS
from core.market import ListingError, moderate, send_for_review
from core.utils import format_prices
from db.ads import get_ad
from db.catalog import catalog

router = Router()


@router.callback_query(F.data.startswith("queue:"))
async def queue(c):
    if c.from_user.id not in ADMIN_IDS:
        return await c.answer("Нет доступа", show_alert=True)
    page = int(c.data.split(":")[1])
    ads, total = await catalog(c.from_user.id, scope="queue", limit=8, offset=page * 8)
    rows = [[InlineKeyboardButton(
        text=f"#{ad['product_number']} · {ad['game'][:26]} · {format_prices(ad)}",
        callback_data=f"review:{ad['id']}"
    )] for ad in ads]
    nav = []
    if page:
        nav.append(InlineKeyboardButton(text="← Назад", callback_data=f"queue:{page-1}"))
    if (page+1)*8 < total:
        nav.append(InlineKeyboardButton(text="Далее →", callback_data=f"queue:{page+1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Админ-панель", callback_data="admin_panel")])
    await c.message.edit_text(
        f"📥 <b>Очередь модерации · {total}</b>\n\n"
        + ("Выбери заявку для проверки." if ads else "Здесь больше нет заявок."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await c.answer()


@router.callback_query(F.data.startswith("review:"))
async def review(c):
    if c.from_user.id not in ADMIN_IDS:
        return await c.answer("Нет доступа", show_alert=True)
    ad = await get_ad(int(c.data.split(":")[1]))
    if not ad or ad["status"] != "pending":
        return await c.answer("Заявка уже обработана", show_alert=True)
    await c.answer()
    await send_for_review(c.bot, c.from_user.id, ad)


@router.callback_query(F.data.startswith("approve:") | F.data.startswith("reject:"))
async def decision(c):
    action, raw_id = c.data.split(":", 1)
    if not raw_id.isdecimal():
        return await c.answer("Неверный номер заявки", show_alert=True)
    try:
        text = await moderate(c.bot, c.from_user.id, int(raw_id), approve=action == "approve")
    except ListingError as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Очередь", callback_data="queue:0")]
    ]))
