"""SQLite database connection, schema migration, and multi-user helpers."""

from __future__ import annotations

import os
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "inventory.db"

DEFAULT_SETTINGS: dict[str, str] = {
    "expiry_warn_days": "7",
    "expiry_urgent_days": "3",
}


def get_db_path() -> Path:
    env_path = os.environ.get("SMART_INVENTORY_DB", "").strip()
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def normalize_name(name: str) -> str:
    """Normalize item names for consistent grouping across inventory and history."""
    cleaned = unicodedata.normalize("NFKC", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.lower()


def now_iso() -> str:
    return datetime.now().isoformat()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


def init_db() -> None:
    """Create database tables and safely migrate legacy single-user schemas."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                expiry_warn_days INTEGER NOT NULL DEFAULT 7,
                expiry_urgent_days INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                category TEXT NOT NULL,
                storage_location TEXT DEFAULT '常溫儲藏',
                quantity REAL NOT NULL DEFAULT 1,
                unit TEXT DEFAULT '個',
                purchase_date TEXT,
                expiry_date TEXT,
                status TEXT DEFAULT 'active',
                ai_confidence REAL,
                ai_notes TEXT,
                image_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS purchase_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                item_name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                category TEXT,
                quantity REAL DEFAULT 1,
                unit TEXT DEFAULT '個',
                purchase_date TEXT NOT NULL,
                consumed_date TEXT,
                source TEXT NOT NULL DEFAULT 'usage',
                explicit_cycle_days REAL,
                notes TEXT,
                created_at TEXT NOT NULL
            );
            """
        )

        # Safe non-destructive migrations if an older DB exists without user_id
        if "user_id" not in _column_names(conn, "items"):
            conn.execute("ALTER TABLE items ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")

        if "user_id" not in _column_names(conn, "purchase_history"):
            conn.execute("ALTER TABLE purchase_history ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")

        # alert_states table: upgrade from (alert_key PK) -> (user_id, alert_key PK)
        alert_table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alert_states'"
        ).fetchone()
        if not alert_table:
            conn.execute(
                """
                CREATE TABLE alert_states (
                    user_id INTEGER NOT NULL DEFAULT 1,
                    alert_key TEXT NOT NULL,
                    snoozed_until TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, alert_key)
                )
                """
            )
        elif "user_id" not in _column_names(conn, "alert_states"):
            conn.executescript(
                """
                ALTER TABLE alert_states RENAME TO alert_states_legacy;
                CREATE TABLE alert_states (
                    user_id INTEGER NOT NULL DEFAULT 1,
                    alert_key TEXT NOT NULL,
                    snoozed_until TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, alert_key)
                );
                INSERT INTO alert_states (user_id, alert_key, snoozed_until, updated_at)
                SELECT 1, alert_key, snoozed_until, updated_at FROM alert_states_legacy;
                DROP TABLE alert_states_legacy;
                """
            )

        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_items_user_norm_status
                ON items(user_id, normalized_name, status);

            CREATE INDEX IF NOT EXISTS idx_items_user_expiry
                ON items(user_id, expiry_date, status);

            CREATE INDEX IF NOT EXISTS idx_history_user_norm_date
                ON purchase_history(user_id, normalized_name, purchase_date);
            """
        )

        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )


def get_settings_dict(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    result = dict(DEFAULT_SETTINGS)
    for row in rows:
        result[row["key"]] = row["value"]
    return result


def get_user_thresholds(conn: sqlite3.Connection, user_id: int) -> tuple[int, int]:
    """Return (warn_days, urgent_days) for the specified user."""
    row = conn.execute(
        "SELECT expiry_warn_days, expiry_urgent_days FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row:
        return int(row["expiry_warn_days"]), int(row["expiry_urgent_days"])
    settings = get_settings_dict(conn)
    return int(settings.get("expiry_warn_days", 7)), int(settings.get("expiry_urgent_days", 3))
