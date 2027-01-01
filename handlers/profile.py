from html import escape

from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardButton

from core.constants import STATUS_NAMES
from core.utils import format_prices, rating_text
from db.catalog import catalog
from db.stats import get_profile
from db.users import save_user
from keyboards.common import main_menu

router = Router()


@router.callback_query(F.data == "profile")
async def profile(callback: CallbackQuery):
    user = callback.from_user
    await save_user(user)
    p = await get_profile(user.id)
    reputation = "оценка администрации" if p["rating_count"] else "стартовый рейтинг"
    badges = "\n".join(
        ("🏅 " + a["name"] if a["earned"] else "▫️ " + a["description"])
        for a in p["achievements"]
    )
    text = (
        f"👤 <b>{escape(user.full_name)}</b> · <code>{user.id}</code>\n"
        f"⭐ {rating_text(p['rating'])}/5 · {reputation}\n\n"
        f"Объявлений: {p['ads']} · На проверке: {p['pending']}\n"
        f"В продаже: {p['published']} · Продано: {p['sold']}\n"
        f"Заказов выполнено: {p['completed']}\n"
        f"В избранном: {p['favorites']} · Приглашено: {p['referrals']}\n\n"
        f"<b>Достижения</b>\n{badges}"
    )
    await callback.message.edit_text(text, reply_markup=main_menu(user.id))
    await callback.answer()


@router.callback_query((F.data == "my_ads") | F.data.startswith("my_ads:"))
async def my_ads(callback: CallbackQuery):
    page = int(callback.data.partition(":")[2] or 0)
    uid = callback.from_user.id
    rows, total = await catalog(uid, scope="mine", limit=8, offset=page*8)
    parts = [f"📋 <b>Мои объявления · {total}</b>"]
    if not rows:
        parts.append("У вас пока нет объявлений.")
    for row in rows:
        status = STATUS_NAMES.get(row["status"], row["status"])
        line = f"#{row['product_number']} · {escape(row['game'])}\n{format_prices(row)} · {status}"
        if row["status"] == "rejected" and row["review_note"]:
            line += "\nПричина: " + escape(row["review_note"])
        parts.append(line)
    kb = main_menu(uid)
    nav = []
    if page:
        nav.append(InlineKeyboardButton(text="← Назад", callback_data=f"my_ads:{page-1}"))
    if (page+1)*8 < total:
        nav.append(InlineKeyboardButton(text="Далее →", callback_data=f"my_ads:{page+1}"))
    if nav:
        kb.inline_keyboard.insert(0, nav)
    await callback.message.edit_text("\n\n".join(parts), reply_markup=kb)
    await callback.answer()
