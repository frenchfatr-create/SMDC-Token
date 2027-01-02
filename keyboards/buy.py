from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
from config import ADMIN_IDS
from core.constants import KIND_NAMES
from core.utils import format_prices

def buy_categories_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📦 Все товары",callback_data="buy:cat:all")],
        [InlineKeyboardButton(text="💎 НФИ", callback_data="buy:cat:nfi")],
        [InlineKeyboardButton(text="🪪 Аккаунты",callback_data="buy:cat:account"),InlineKeyboardButton(text="🪙 Валюта",callback_data="buy:cat:currency")],
        [InlineKeyboardButton(text="🛠 Услуги",callback_data="buy:cat:service"),InlineKeyboardButton(text="📦 Другое",callback_data="buy:cat:other")],
        [InlineKeyboardButton(text="🔎 Поиск",callback_data="buy:search"),InlineKeyboardButton(text="❤️ Избранное",callback_data="favorites")],
        [InlineKeyboardButton(text="🔙 Главное меню",callback_data="back_menu")]
    ])

def product_list_kb(ads, page=0, total=0, kind="all", key="-", sort="new"):
    def nav(text, index, mode):
        return InlineKeyboardButton(text=text, callback_data=f"browse:{kind}:{index}:{mode}:{key}")

    rows = []
    for ad in ads:
        title = ad["game"].replace("\n", " ")[:24]
        rows.append([InlineKeyboardButton(
            text=f"#{ad['product_number']} · {title} · {format_prices(ad)}",
            callback_data=f"product:{ad['id']}"
        )])
    if page or total > 10:
        pages = [InlineKeyboardButton(text=f"{page+1}/{max(1,(total+9)//10)}", callback_data="noop")]
        if page:
            pages.insert(0, nav("←", page-1, sort))
        if (page+1)*10 < total:
            pages.append(nav("→", page+1, sort))
        rows.append(pages)
    if total > 1:
        modes = [("new", "Новые"), ("low", "Цена ↑"), ("high", "Цена ↓"), ("rating", "★")]
        rows.append([nav(label, 0, mode) if mode != sort else
                     InlineKeyboardButton(text="✓ "+label, callback_data="noop")
                     for mode, label in modes])
    rows.append([InlineKeyboardButton(text="🔎 Поиск", callback_data="buy:search"),
                 InlineKeyboardButton(text="📂 Категории", callback_data="buy")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_kb(ad_id,seller_id,viewer_id,favorite=False,payment="card"):
    rows=[
        [InlineKeyboardButton(text="🛒 Купить через бота",callback_data=f"sm_order:ad:{ad_id}")],
        [InlineKeyboardButton(text="👤 Связаться с продавцом",callback_data=f"contact:{ad_id}")],
        [InlineKeyboardButton(text=("❤️ Убрать из избранного" if favorite else "🤍 В избранное"),callback_data=f"favorite:{ad_id}")],
        [InlineKeyboardButton(text="⚠️ Пожаловаться",callback_data=f"report:{ad_id}")]
    ]
    if payment == "external":
        rows.pop(0)
    if viewer_id==seller_id or viewer_id in ADMIN_IDS:
        rows.append([InlineKeyboardButton(text="💰 Отметить проданным",callback_data=f"mark_sold:{ad_id}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад",callback_data="buy")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
