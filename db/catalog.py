"""Shared, paginated queries for Telegram and the Mini App."""
import aiosqlite

from config import DB_PATH

SORTS = {"new", "old", "low", "high", "rating"}
CURRENCIES = {"₽", "⭐", "€", "$"}


async def catalog(user_id, *, scope="public", kind="", search="", sort="new",
                  currency="", minimum=None, maximum=None, limit=12, offset=0):
    where = []
    args = [user_id]
    if scope == "mine":
        where.append("a.user_id=?")
        args.append(user_id)
    elif scope == "queue":
        where.append("a.status='pending'")
        sort = "old"
    elif scope in ("public", "favorites"):
        where.append("a.status='published'")
        if scope == "favorites":
            where.append("f.ad_id IS NOT NULL")
    else:
        raise ValueError("Unknown catalog scope")

    if kind and kind != "all":
        where.append("a.kind=?")
        args.append(kind)
    if search:
        term = search.strip().casefold()
        where.append("""(instr(fold(a.game), ?) OR instr(fold(a.description), ?)
            OR instr(fold(a.username), ?) OR CAST(a.product_number AS TEXT)=?)""")
        args.extend([term, term, term.removeprefix("@") or term, term.removeprefix("#")])

    amount = "a.price_stars" if currency == "⭐" else "a.price"
    if currency == "⭐":
        where.append("a.price_stars>0 AND a.payment IN ('stars','both')")
    elif currency:
        where.append("a.currency=? AND a.payment!='stars'")
        args.append(currency)
    else:
        amount = "CASE WHEN a.payment='stars' THEN a.price_stars ELSE a.price END"
    if minimum is not None or maximum is not None:
        if not currency:
            raise ValueError("Укажи валюту для фильтра по цене")
        if minimum is not None:
            where.append(f"{amount} >= ?")
            args.append(minimum)
        if maximum is not None:
            where.append(f"{amount} <= ?")
            args.append(maximum)

    # Keep unrelated currencies in separate groups instead of converting them.
    group = "" if currency else "CASE WHEN a.payment='stars' THEN '⭐' ELSE a.currency END, "
    order = {
        "new": "a.id DESC", "old": "a.id",
        "rating": "seller_rating DESC, a.id DESC",
        "low": f"{group}{amount}, a.id DESC",
        "high": f"{group}{amount} DESC, a.id DESC",
    }[sort]
    source = f"""
        FROM ads a
        LEFT JOIN favorites f ON f.user_id=? AND f.ad_id=a.id
        WHERE {' AND '.join(where)}
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if search:
            await db.create_function("fold", 1, lambda s: (s or "").casefold())
        await db.execute("BEGIN")
        total = (await db.execute_fetchall("SELECT COUNT(*) " + source, args))[0][0]
        rows = await db.execute_fetchall(f"""
            SELECT a.*, f.ad_id IS NOT NULL AS favorite,
                COALESCE((SELECT rating FROM users WHERE user_id=a.user_id),3.5) AS seller_rating
            {source} ORDER BY {order} LIMIT ? OFFSET ?
        """, (*args, limit, offset))
        return rows, total
