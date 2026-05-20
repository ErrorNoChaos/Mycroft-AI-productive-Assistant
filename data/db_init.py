import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import DB_PATH, MEMORY_PATH, PREFERENCES_PATH


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            deadline TEXT,
            estimated_days INTEGER,
            start_date TEXT,
            status TEXT DEFAULT 'pending',
            calendar_synced INTEGER DEFAULT 0,
            created_at TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            content TEXT NOT NULL,
            created_at TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            created_at TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS local_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            start_date TEXT,
            end_date TEXT,
            created_at TEXT
        )
        """
    )

    conn.commit()
    conn.close()

    os.makedirs(os.path.dirname(MEMORY_PATH), exist_ok=True)
    if not os.path.exists(MEMORY_PATH) or os.path.getsize(MEMORY_PATH) == 0:
        with open(MEMORY_PATH, "w", encoding="utf-8") as f:
            f.write("[]")

    if not os.path.exists(PREFERENCES_PATH) or os.path.getsize(PREFERENCES_PATH) == 0:
        with open(PREFERENCES_PATH, "w", encoding="utf-8") as f:
            f.write('{"style_rules": [], "phrase_replacements": []}')

    print("✅ Database initialized successfully.")


if __name__ == "__main__":
    init_db()
