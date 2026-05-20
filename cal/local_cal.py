import sqlite3
from datetime import datetime

from config.settings import DB_PATH


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_local_event(title, start_date, end_date):
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO local_events (title, start_date, end_date, created_at) VALUES (?, ?, ?, ?)",
            (title, start_date, end_date, datetime.now().isoformat(timespec="seconds")),
        )
        return cur.lastrowid


def get_local_events():
    with _connect() as conn:
        return conn.execute(
            "SELECT id, title, start_date, end_date, created_at FROM local_events ORDER BY start_date"
        ).fetchall()
