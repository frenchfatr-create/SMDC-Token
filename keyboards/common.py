from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from config import ADMIN_IDS, SUPPORT_URL, WEBAPP_URL


def support_button():
    if SUPPORT_URL:
        return InlineKeyboardButton(text="🆘 Поддержка", url=SUPPORT_URL)
    return InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")


def main_menu(user_id=None):
    rows=[[InlineKeyboardButton(text="🎮 Super Mechs",callback_data="sm_menu")],[InlineKeyboardButton(text="👥 Рефералы",callback_data="referral_info")],[InlineKeyboardButton(text="🛍 Купить",callback_data="buy"),InlineKeyboardButton(text="📦 Продать товар",callback_data="sell")],[InlineKeyboardButton(text="👤 Мой профиль",callback_data="profile"),InlineKeyboardButton(text="📋 Мои объявления",callback_data="my_ads")],[InlineKeyboardButton(text="🧾 Мои заказы",callback_data="my_orders")],[InlineKeyboardButton(text="ℹ️ Правила",callback_data="rules"),support_button()]]
    if WEBAPP_URL.startswith("https://"):
        rows.insert(0, [InlineKeyboardButton(text="Открыть SMDC Market", web_app=WebAppInfo(url=WEBAPP_URL))])
        base, sep, fragment = WEBAPP_URL.partition("#")
        gifts_url = base + ("&" if "?" in base else "?") + "section=nft" + sep + fragment
        rows.insert(1, [InlineKeyboardButton(text="🎁 NFT-каталог", web_app=WebAppInfo(url=gifts_url))])
    if user_id in ADMIN_IDS: rows.append([InlineKeyboardButton(text="⚙️ Админ-панель",callback_data="admin_panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
def cancel_kb(): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена",callback_data="cancel_sell")]])
