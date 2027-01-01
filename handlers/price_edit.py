from aiogram import Router, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from core.channel import edit_ad_channel_post
from core.utils import format_prices
from db.ads import get_ad, update_ad_price, update_ad_prices
from keyboards.common import main_menu
from states.forms import PriceEdit

router = Router()


def can_edit(ad, uid):
    return ad and (uid in ADMIN_IDS or uid == ad["user_id"]) and ad["status"] in ("pending", "published")


@router.callback_query(F.data.startswith("price_edit:menu:"))
async def price_menu(c, state):
    ad_id = int(c.data.split(":")[2])
    ad = await get_ad(ad_id)
    if not can_edit(ad, c.from_user.id):
        return await c.answer("Нет доступа или товар недоступен", show_alert=True)
    await state.clear()
    await state.update_data(ad_id=ad_id)
    await state.set_state(PriceEdit.new_price)
    unit = "Stars" if ad["payment"] == "stars" else ad["currency"]
    cancel = InlineKeyboardButton(text="Отмена", callback_data=f"price_edit:cancel:{ad_id}")
    await c.message.answer(
        f"💰 Товар #{ad['product_number']} · {format_prices(ad)}\nВведите новую цену в {unit}.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[cancel]]))
    await c.answer()


@router.callback_query(F.data.startswith("price_edit:cancel:"))
async def cancel(c, state):
    await state.clear()
    await c.message.edit_text("Изменение цены отменено.", reply_markup=main_menu(c.from_user.id))
    await c.answer()


@router.message(PriceEdit.new_price)
async def receive(m, state):
    ad_id = (await state.get_data())["ad_id"]
    ad = await get_ad(ad_id)
    if not can_edit(ad, m.from_user.id):
        await state.clear()
        return await m.answer("Нет доступа или товар недоступен")
    stars = ad["payment"] == "stars"
    try:
        price = float((m.text or "").replace(",", ".").strip().rstrip("₽⭐€$"))
        if not 0 < price <= 10_000_000 or price != round(price, 2) or (stars and not price.is_integer()):
            raise ValueError
    except ValueError:
        return await m.answer("Укажите положительную цену. Stars должны быть целыми.")
    if stars:
        await update_ad_prices(ad_id, stars=int(price))
    else:
        await update_ad_price(ad_id, price)
    await state.clear()
    updated = await get_ad(ad_id)
    if updated["status"] == "published":
        await edit_ad_channel_post(m.bot, updated, "Не продан")
    await m.answer(f"✅ Товар #{updated['product_number']} · {format_prices(ad)} → {format_prices(updated)}",
                   reply_markup=main_menu(m.from_user.id))
