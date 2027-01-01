import json
import logging
from html import escape

from aiogram import Router, F
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    InputMediaPhoto,
    InputMediaVideo,
)

from core.constants import KIND_NAMES, PAY_NAMES
from core.utils import format_prices, rating_text, seller_label
from core.market import ListingError, sell_listing
from db.ads import get_ad
from db.catalog import catalog
from db.users import get_user_rating
from db.favorites import (
    toggle_favorite,
    is_favorite,
)
from db.complaints import create_complaint
from db.logs import write_log

from keyboards.buy import (
    buy_categories_kb,
    product_list_kb,
    product_kb,
)

from keyboards.common import main_menu
from states.forms import (
    BuySearch,
    ComplaintState,
)


router = Router()
bot_ref = None


def set_bot(bot):
    global bot_ref
    bot_ref = bot


# =========================================================
# СПИСОК ТОВАРОВ
# =========================================================

async def send_page(target, user_id, kind="all", page=0, sort="new", search="", key="-", *, edit=True):
    favorites = kind == "favorites"
    rows, total = await catalog(
        user_id, scope="favorites" if favorites else "public",
        kind="" if favorites else kind, search=search, sort=sort,
        limit=10, offset=page * 10,
    )
    title = "Избранное" if favorites else KIND_NAMES.get(kind, "Все товары")
    if search:
        title = f"Поиск · {search}"
    text = f"🛍 <b>{escape(title)}</b>\n\nНайдено: <b>{total}</b>"
    if sort in ("low", "high"):
        text += "\nЦены сгруппированы по валюте."
    send = target.edit_text if edit and target.text else target.answer
    await send(text, reply_markup=product_list_kb(rows, page, total, kind, key, sort))


@router.callback_query(F.data == "buy")
async def buy(c, state):
    await state.clear()
    send = c.message.edit_text if c.message.text else c.message.answer
    await send("🛍 <b>МАГАЗИН</b>\n\nВыберите категорию или поиск.",
               reply_markup=buy_categories_kb())
    await c.answer()


@router.callback_query(F.data.startswith("buy:cat:") | (F.data == "favorites"))
async def category(c):
    await send_page(c.message, c.from_user.id, kind=c.data.split(":")[-1])
    await c.answer()


@router.callback_query(F.data.startswith("browse:"))
async def page(c, state):
    _, kind, p, sort, key = c.data.split(":")
    data = await state.get_data()
    search = ""
    if key != "-":
        if key != data.get("query_key"):
            return await c.answer("Поиск устарел. Повторите запрос.", show_alert=True)
        search = data["catalog_query"]
    await send_page(c.message, c.from_user.id, kind, int(p), sort, search, key)
    await c.answer()


@router.callback_query(F.data.startswith("page:"))
async def old_page(c):
    # Keyboards sent before the upgrade.
    _, kind, p, query = c.data.split(":", 3)
    if query:
        return await c.answer("Повторите поиск в обновлённом меню.", show_alert=True)
    await send_page(c.message, c.from_user.id, kind, int(p))
    await c.answer()


@router.callback_query(F.data == "noop")
async def noop(c):
    await c.answer()


@router.callback_query(F.data == "buy:search")
async def search_start(c, state):
    await state.clear()
    await state.set_state(BuySearch.query)
    await c.message.edit_text(
        "🔎 <b>ПОИСК</b>\n\nВведите игру, описание, имя продавца или номер товара.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Отмена", callback_data="buy")]
        ]))
    await c.answer()


@router.message(BuySearch.query)
async def search_result(m, state):
    q = (m.text or "").strip()
    if not 1 <= len(q) <= 100:
        return await m.answer("Введите запрос до 100 символов.")
    # Telegram limits callback_data to 64 bytes. Keep Cyrillic queries in the FSM.
    await state.clear()
    key = str(m.message_id)
    await state.update_data(catalog_query=q, query_key=key)
    await send_page(m, m.from_user.id, search=q, key=key, edit=False)


# =========================================================
# ТОВАР
# =========================================================

@router.callback_query(
    F.data.startswith("product:")
)
async def product(c):

    try:
        i = int(
            c.data.split(
                ":",
                1,
            )[1]
        )

    except Exception:
        await c.answer(
            "Ошибка товара.",
            show_alert=True,
        )
        return

    ad = await get_ad(i)

    if (
        not ad
        or ad["status"] != "published"
    ):
        await c.answer(
            "Товар больше недоступен.",
            show_alert=True,
        )
        return

    rating, _ = await get_user_rating(
        ad["user_id"]
    )

    fav = await is_favorite(
        c.from_user.id,
        i,
    )

    # -----------------------------------------------------
    # ТЕКСТ ОБЪЯВЛЕНИЯ
    # -----------------------------------------------------

    text = (
        f"📦 <b>Товар #{ad['product_number']}</b>\n\n"

        f"🪪 <b>Вид:</b> "
        f"{escape(KIND_NAMES.get(ad['kind'], ad['kind']))}\n"

        f"🎮 <b>Игра:</b> "
        f"{escape(ad['game'])}\n"

        f"👑 <b>Статус:</b> Не продан\n"

        f"💰 <b>Цена:</b> "
        f"{format_prices(ad)}\n"

        f"💳 <b>Оплата:</b> "
        f"{escape(PAY_NAMES.get(ad['payment'], ad['payment']))}\n\n"

        f"👤 <b>Продавец "
        f"(SMDC {rating_text(rating)}/5):</b> "
        f"{escape(seller_label(ad))}\n\n"

        f"📖 <b>Информация:</b>\n"
        f"{escape(ad['description'])}"
    )

    # -----------------------------------------------------
    # МЕДИА
    # -----------------------------------------------------

    media = json.loads(
        ad["media_json"] or "[]"
    )

    # Максимум 3 файла.
    media = media[:3]

    keyboard = product_kb(i, ad["user_id"], c.from_user.id, fav, ad["payment"])
    await c.answer()
    try:
        # Keep actions on the text message so long descriptions and edits work.
        if len(media) == 1:
            item = media[0]
            send = c.message.answer_photo if item["type"] == "photo" else c.message.answer_video
            await send(item["file_id"])
        elif media:
            album = [
                (InputMediaPhoto if item["type"] == "photo" else InputMediaVideo)(media=item["file_id"])
                for item in media
            ]
            await c.message.answer_media_group(media=album)
    except Exception:
        logging.exception("Cannot show media for ad %s", i)
    await c.message.answer(text, reply_markup=keyboard)


# =========================================================
# ИЗБРАННОЕ
# =========================================================

@router.callback_query(
    F.data.startswith("favorite:")
)
async def favorite(c):

    i = int(
        c.data.split(":")[1]
    )

    ad = await get_ad(i)

    if (
        not ad
        or ad["status"] != "published"
    ):
        await c.answer(
            "Товар недоступен.",
            show_alert=True,
        )
        return

    result = await toggle_favorite(
        c.from_user.id,
        i,
    )

    await c.answer(
        "❤️ Добавлено в избранное"
        if result
        else
        "🤍 Убрано из избранного"
    )

    try:

        await c.message.edit_reply_markup(
            reply_markup=product_kb(
                i,
                ad["user_id"],
                c.from_user.id,
                result,
                ad["payment"],
            )
        )

    except Exception:
        pass


# =========================================================
# КОНТАКТ ПРОДАВЦА
# =========================================================

@router.callback_query(
    F.data.startswith("contact:")
)
async def contact(c):

    i = int(
        c.data.split(":")[1]
    )

    ad = await get_ad(i)

    if (
        not ad
        or ad["status"] != "published"
    ):
        await c.answer(
            "Товар недоступен.",
            show_alert=True,
        )
        return

    await c.message.answer(
        "👤 <b>Контакт продавца</b>\n\n"
        f"{escape(ad['contact'])}"
    )

    await c.answer()


# =========================================================
# ЖАЛОБА
# =========================================================

@router.callback_query(
    F.data.startswith("report:")
)
async def complaint_start(
    c,
    state,
):

    i = int(
        c.data.split(":")[1]
    )

    ad = await get_ad(i)

    if (
        not ad
        or ad["status"] != "published"
    ):
        await c.answer(
            "Товар недоступен.",
            show_alert=True,
        )
        return

    await state.clear()

    await state.update_data(
        ad_id=i
    )

    await state.set_state(
        ComplaintState.reason
    )

    await c.message.answer(
        "⚠️ <b>ЖАЛОБА</b>\n\n"
        "Опишите причину жалобы одним сообщением."
    )

    await c.answer()


@router.message(
    ComplaintState.reason
)
async def complaint_receive(
    m,
    state,
):

    d = await state.get_data()

    reason = (
        m.text or ""
    ).strip()

    if (
        not reason
        or len(reason) > 1000
    ):
        await m.answer(
            "❌ Напишите причину "
            "до 1000 символов."
        )
        return

    cid = await create_complaint(
        int(d["ad_id"]),
        m.from_user.id,
        reason,
    )

    await write_log(
        bot_ref,
        m.from_user.id,
        "COMPLAINT",
        f"Жалоба #{cid} "
        f"на товар DB {d['ad_id']}",
    )

    await state.clear()

    await m.answer(
        "✅ Жалоба отправлена администрации. "
        "Спасибо.",
        reply_markup=main_menu(
            m.from_user.id
        ),
    )


# =========================================================
# ПРОДАНО
# =========================================================

@router.callback_query(
    F.data.startswith("mark_sold:")
)
async def mark_sold(c):
    try:
        number = await sell_listing(c.bot, c.from_user.id, int(c.data.split(":")[1]))
    except ListingError as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Продано")
    send = c.message.edit_text if c.message.text else c.message.answer
    await send(f"💰 Товар #{number} отмечен как проданный и скрыт из каталога.",
               reply_markup=main_menu(c.from_user.id))
