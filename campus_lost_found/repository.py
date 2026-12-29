"""SQLite storage. Each operation owns its connection and transaction."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .config import CATEGORIES


@contextmanager
def _database(path, *, write=False):
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                # Acquire the writer lock before any read used for a subsequent write.
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def init_db(db_path):
    """Create missing tables and upgrade existing rows without recreating the database."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with _database(db_path, write=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                location TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT '待認領',
                claimer TEXT,
                registered_at TEXT,
                claimed_at TEXT
            )""")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(items)")}
        if not {"id", "category", "location", "description", "status", "claimer"} <= columns:
            raise sqlite3.DatabaseError("資料庫的 items 欄位與此程式不相容。")
        # A missing historical date stays NULL. The actual registration time is unknown.
        if "registered_at" not in columns:
            conn.execute("ALTER TABLE items ADD COLUMN registered_at TEXT")
        if "claimed_at" not in columns:
            conn.execute("ALTER TABLE items ADD COLUMN claimed_at TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS items_claimer ON items(claimer, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS items_search ON items(status, category, location)")
        conn.executemany(
            "INSERT OR IGNORE INTO categories (name) VALUES (?)", ((name,) for name in CATEGORIES)
        )


def add_item(db_path, category, location, description):
    with _database(db_path, write=True) as conn:
        cursor = conn.execute(
            "INSERT INTO items (category, location, description, registered_at) "
            "VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
            (category, location, description),
        )
        return cursor.lastrowid


def get_item(db_path, item_id):
    with _database(db_path) as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None


def find_items(db_path, category=None, location=None):
    """Return unclaimed items only. Never include a claimant in search results."""
    sql = (
        "SELECT id, category, location, description, registered_at "
        "FROM items WHERE status = '待認領'"
    )
    params = []
    if category is not None:
        sql += " AND category = ?"
        params.append(category)
    if location is not None:
        sql += " AND location = ?"
        params.append(location)
    with _database(db_path) as conn:
        return [dict(row) for row in conn.execute(sql + " ORDER BY id DESC", params)]


def claim_item(db_path, item_id, claimer, limit):
    """Check both invariants under the same lock, including across processes."""
    with _database(db_path, write=True) as conn:
        item = conn.execute(
            "SELECT category, status FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None:
            return "missing", None
        if item["status"] != "待認領":
            return "claimed", None
        claimed = conn.execute(
            "SELECT COUNT(*) FROM items WHERE status = '已認領' AND claimer = ?", (claimer,)
        ).fetchone()[0]
        if claimed >= limit:
            return "limit", None
        conn.execute(
            "UPDATE items SET status = '已認領', claimer = ?, claimed_at = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (claimer, item_id),
        )
        return "ok", item["category"]


def category_stats(db_path):
    with _database(db_path) as conn:
        rows = conn.execute("""
            SELECT c.name AS 類別,
                   COUNT(i.id) AS 總件數,
                   COUNT(CASE WHEN i.status = '待認領' THEN 1 END) AS 待認領,
                   COUNT(CASE WHEN i.status = '已認領' THEN 1 END) AS 已認領
            FROM categories c
            LEFT JOIN items i ON i.category = c.name
            GROUP BY c.name
            ORDER BY c.rowid""")
        return [dict(row) for row in rows]
