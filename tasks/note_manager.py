import sqlite3
from datetime import datetime

from config.settings import DB_PATH


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_note(title, content):
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
            (title, content, datetime.now().isoformat(timespec="seconds")),
        )
        return cur.lastrowid


def get_all_notes():
    with _connect() as conn:
        return conn.execute(
            "SELECT id, title, content, created_at FROM notes ORDER BY created_at DESC"
        ).fetchall()


def delete_note(title):
    with _connect() as conn:
        cur = conn.execute("DELETE FROM notes WHERE title LIKE ?", (f"%{title}%",))
        return cur.rowcount
