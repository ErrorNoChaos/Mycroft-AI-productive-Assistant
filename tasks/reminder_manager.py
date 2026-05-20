import sqlite3
from datetime import datetime

from config.settings import DB_PATH


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_reminder(title, remind_at):
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO reminders (title, remind_at, done, created_at) VALUES (?, ?, 0, ?)",
            (title, remind_at, datetime.now().isoformat(timespec="seconds")),
        )
        return cur.lastrowid


def get_due_reminders():
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _connect() as conn:
        return conn.execute(
            """
            SELECT id, title, remind_at, done, created_at
            FROM reminders
            WHERE remind_at <= ? AND done = 0
            ORDER BY remind_at
            """,
            (now,),
        ).fetchall()


def mark_reminder_done(reminder_id):
    with _connect() as conn:
        conn.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))


def delete_reminder(title):
    with _connect() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE title LIKE ?", (f"%{title}%",))
        return cur.rowcount
