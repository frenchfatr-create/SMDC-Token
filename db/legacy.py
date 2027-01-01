"""One-way import of the previous Mini App database. Never write to it."""
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from config import DATA_DIR
from db.ads import insert_ad

MIGRATION = "webapp_market_import_v1"


async def import_listings(db):
    source = Path(DATA_DIR) / "webapp_market.db"
    if not source.is_file():
        return
    if await db.execute_fetchall("SELECT 1 FROM settings WHERE key=?", (MIGRATION,)):
        return

    async with aiosqlite.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as old:
        old.row_factory = aiosqlite.Row
        if not await old.execute_fetchall(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='listings'"
        ):
            return
        async with old.execute("SELECT * FROM listings ORDER BY id") as rows:
            async for row in rows:
                created = datetime.fromtimestamp(row["created_at"], timezone.utc).isoformat()
                username = (row["username"] or "").lstrip("@")
                await db.execute(
                    """INSERT OR IGNORE INTO users(user_id, username, first_name, created_at)
                       VALUES (?, ?, '', ?)""", (row["user_id"], username, created)
                )
                status = {"approved": "published", "rejected": "rejected"}.get(
                    row["status"], "pending"
                )
                await insert_ad(db, {
                    "game": row["title"], "kind": "account",
                    "description": row["description"],
                    "contact": "@" + username if username else "Не указан",
                    "price": row["price"], "currency": row["currency"],
                    "payment": "card" if row["currency"] == "₽" else "external",
                }, row["user_id"], username, created=created, status=status,
                    legacy_id=row["id"])
    # The marker is committed with the rows, even if the process is restarted.
    await db.execute("INSERT INTO settings(key,value) VALUES(?, '1')", (MIGRATION,))
