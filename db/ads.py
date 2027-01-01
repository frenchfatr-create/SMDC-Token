import json
from datetime import datetime, timezone, timedelta

import aiosqlite

from config import DB_PATH, AD_EXPIRY_DAYS


def now():
    return datetime.now(timezone.utc).isoformat()


async def assign_number(db, ad_id):
    # Imported or manually renumbered ads may already use this public number.
    await db.execute("""
        UPDATE ads SET product_number = CASE
            WHEN EXISTS (SELECT 1 FROM ads WHERE product_number = ?)
            THEN (SELECT MAX(product_number) + 1 FROM ads)
            ELSE ? END
        WHERE id = ?
    """, (ad_id, ad_id, ad_id))


async def insert_ad(db, data, user_id, username, *, created=None, status="pending", legacy_id=None):
    created = created or now()
    currency = data.get("currency", "₽")
    price = float(data.get("price_rub", data.get("price", 0)) or 0)
    cur = await db.execute("""
        INSERT INTO ads(
            user_id, username, kind, game, description, contact, payment,
            price, price_rub, price_stars, tokens, status, created_at,
            media_json, updated_at, currency, legacy_listing_id, published_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        user_id, username or "", data["kind"], data["game"], data["description"],
        data["contact"], data["payment"], price, price if currency == "₽" else 0,
        int(data.get("price_stars") or 0), int(data.get("tokens") or 0),
        status, created, json.dumps(data.get("media", []), ensure_ascii=False),
        created, currency, legacy_id, created if status == "published" else None,
    ))
    await assign_number(db, cur.lastrowid)
    return cur.lastrowid


async def create_ad(data, user_id, username):
    async with aiosqlite.connect(DB_PATH) as db:
        ad_id = await insert_ad(db, data, user_id, username)
        await db.commit()
        return ad_id


async def get_ad(i):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cur = await db.execute(
            "SELECT * FROM ads WHERE id=?",
            (i,),
        )

        return await cur.fetchone()


async def get_ad_by_product_number(n):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cur = await db.execute(
            "SELECT * FROM ads WHERE product_number=?",
            (n,),
        )

        return await cur.fetchone()


async def claim_pending(i, *, reject=False, note="", admin_id=None):
    """Only one moderator (Telegram or web) may decide on a pending ad."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            UPDATE ads SET status=?, updated_at=?, review_note=?, reviewed_by=?
            WHERE id=? AND status='pending'
        """, ("rejected" if reject else "publishing", now(), note, admin_id, i))
        await db.commit()
        return cur.rowcount == 1


async def set_status(i, status):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE ads
            SET status=?,
                updated_at=?
            WHERE id=?
            """,
            (
                status,
                now(),
                i,
            ),
        )

        await db.commit()


async def mark_sold(i):
    """
    Переводит объявление в sold только если оно ещё опубликовано.

    Возвращает True, если статус реально изменился.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            UPDATE ads
            SET status='sold',
                updated_at=?
            WHERE id=?
              AND status='published'
            """,
            (
                now(),
                i,
            ),
        )

        await db.commit()

        return cur.rowcount == 1


async def set_published(i, message_id):
    published = now()
    expires = None

    if AD_EXPIRY_DAYS > 0:
        expires = (
            datetime.now(timezone.utc)
            + timedelta(days=AD_EXPIRY_DAYS)
        ).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE ads
            SET status='published',
                published_message_id=?,
                published_at=?,
                expires_at=?,
                updated_at=?
            WHERE id=?
            """,
            (
                message_id,
                published,
                expires,
                published,
                i,
            ),
        )

        await db.commit()


async def update_ad_media(i, media):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE ads
            SET media_json=?,
                updated_at=?
            WHERE id=?
            """,
            (
                json.dumps(
                    media,
                    ensure_ascii=False,
                ),
                now(),
                i,
            ),
        )

        await db.commit()


async def update_ad_price(i, price):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE ads
            SET price=?,
                price_rub=CASE WHEN currency='₽' THEN ? ELSE 0 END,
                updated_at=?
            WHERE id=?
            """,
            (
                price,
                price,
                now(),
                i,
            ),
        )

        await db.commit()


async def update_ad_prices(
    i,
    rub=None,
    stars=None,
    payment=None,
):
    async with aiosqlite.connect(DB_PATH) as db:
        if rub is not None:
            await db.execute(
                """
                UPDATE ads
                SET price=?,
                    price_rub=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    rub,
                    rub,
                    now(),
                    i,
                ),
            )

        if stars is not None:
            await db.execute(
                """
                UPDATE ads
                SET price_stars=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    stars,
                    now(),
                    i,
                ),
            )

        if payment:
            await db.execute(
                """
                UPDATE ads
                SET payment=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    payment,
                    now(),
                    i,
                ),
            )

        await db.commit()


async def update_product_number(i, n):
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute(
                """
                UPDATE ads
                SET product_number=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    n,
                    now(),
                    i,
                ),
            )

            await db.commit()

            return True

        except aiosqlite.IntegrityError:
            await db.rollback()
            return False


async def get_user_ads_count(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            SELECT COUNT(*)
            FROM ads
            WHERE user_id=?
            """,
            (user_id,),
        )

        return (await cur.fetchone())[0]


async def get_recent_ads(limit=30):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cur = await db.execute(
            """
            SELECT
                product_number,
                id,
                kind,
                game,
                price,
                currency,
                price_rub,
                price_stars,
                payment,
                status,
                review_note,
                tokens
            FROM ads
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        )

        return await cur.fetchall()


async def expire_old_ads():
    if AD_EXPIRY_DAYS <= 0:
        return []

    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(days=AD_EXPIRY_DAYS)
    ).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            SELECT id
            FROM ads
            WHERE status='published'
              AND published_at IS NOT NULL
              AND published_at<?
            """,
            (cutoff,),
        )

        ids = [
            r[0]
            for r in await cur.fetchall()
        ]

        if ids:
            await db.execute(
                """
                UPDATE ads
                SET status='removed',
                    updated_at=?
                WHERE status='published'
                  AND published_at<?
                """,
                (
                    now(),
                    cutoff,
                ),
            )

            await db.commit()

        return ids


async def get_published_user_ads(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cur = await db.execute(
            """
            SELECT *
            FROM ads
            WHERE user_id=?
              AND status='published'
            """,
            (user_id,),
        )

        return await cur.fetchall()
