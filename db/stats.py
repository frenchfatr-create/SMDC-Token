from datetime import datetime, timedelta, timezone

import aiosqlite

from config import DB_PATH


async def get_profile(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall("""
            SELECT COUNT(*) AS ads, COUNT(*) FILTER(WHERE status='published') AS published,
                COUNT(*) FILTER(WHERE published_at IS NOT NULL) AS ever_published,
                COUNT(*) FILTER(WHERE status='pending') AS pending,
                COUNT(*) FILTER(WHERE status='sold') AS sold,
                COALESCE((SELECT rating FROM users WHERE user_id=:uid),3.5) AS rating,
                COALESCE((SELECT rating_count FROM users WHERE user_id=:uid),0) AS rating_count,
                (SELECT COUNT(*) FROM referrals WHERE referrer_id=:uid) AS referrals,
                (SELECT COUNT(*) FROM orders WHERE user_id=:uid AND status='completed') AS completed,
                (SELECT COUNT(*) FROM favorites f JOIN ads a ON a.id=f.ad_id
                 WHERE f.user_id=:uid AND a.status='published') AS favorites
            FROM ads WHERE user_id=:uid
        """, {"uid": user_id})
    result = dict(rows[0])
    result["achievements"] = [
        {"name": name, "description": description, "earned": earned}
        for name, description, earned in (
            ("Первый лот", "Опубликовать объявление", result["ever_published"] > 0),
            ("Первая продажа", "Отметить товар проданным", result["sold"] > 0),
            ("В команде", "Пригласить друга", result["referrals"] > 0),
            ("Высокая оценка", "Получить рейтинг от 4,5", result["rating_count"] > 0 and result["rating"] >= 4.5),
        )
    ]
    return result


async def get_stats():
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)).isoformat() for i in reversed(range(7))]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall("""
            SELECT COUNT(*) AS ads, COUNT(*) FILTER(WHERE status='pending') AS pending,
                COUNT(*) FILTER(WHERE status='published') AS published,
                COUNT(*) FILTER(WHERE status='rejected') AS rejected,
                COUNT(*) FILTER(WHERE status='sold') AS sold,
                COUNT(*) FILTER(WHERE status='removed') AS removed,
                (SELECT COUNT(*) FROM users) AS users,
                (SELECT COUNT(*) FROM orders) AS orders,
                (SELECT COUNT(*) FROM complaints WHERE status='open') AS complaints
            FROM ads
        """)
        counts = dict(await db.execute_fetchall("""
            SELECT substr(created_at,1,10), COUNT(*) FROM ads
            WHERE created_at>=? GROUP BY 1
        """, (days[0],)))
    return {**dict(rows[0]), "week": [{"date": d, "count": counts.get(d, 0)} for d in days]}
