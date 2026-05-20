import sqlite3
from datetime import date, datetime

from config.settings import DB_PATH


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_task(title, deadline, estimated_days, start_date, description=""):
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO tasks
                (title, description, deadline, estimated_days, start_date, status, calendar_synced, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', 0, ?)
            """,
            (
                title,
                description,
                deadline,
                int(estimated_days or 1),
                start_date,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        return cur.lastrowid


def get_all_tasks():
    with _connect() as conn:
        return conn.execute(
            """
            SELECT id, title, description, deadline, estimated_days, start_date, status,
                   calendar_synced, created_at
            FROM tasks
            WHERE status != 'completed'
            ORDER BY COALESCE(start_date, ''), created_at
            """
        ).fetchall()


def get_todays_tasks():
    today = date.today().isoformat()
    with _connect() as conn:
        return conn.execute(
            """
            SELECT id, title, description, deadline, estimated_days, start_date, status,
                   calendar_synced, created_at
            FROM tasks
            WHERE status != 'completed' AND start_date = ?
            ORDER BY created_at
            """,
            (today,),
        ).fetchall()


def complete_task(title):
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE tasks SET status = 'completed' WHERE title LIKE ? AND status != 'completed'",
            (f"%{title}%",),
        )
        return cur.rowcount


def delete_task(title):
    with _connect() as conn:
        cur = conn.execute("DELETE FROM tasks WHERE title LIKE ?", (f"%{title}%",))
        return cur.rowcount


def rename_task(old_title, new_title):
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE tasks SET title = ?, calendar_synced = 0 WHERE title LIKE ? AND status != 'completed'",
            (new_title, f"%{old_title}%"),
        )
        return cur.rowcount


def get_unsynced_tasks():
    with _connect() as conn:
        return conn.execute(
            """
            SELECT id, title, description, deadline, estimated_days, start_date, status,
                   calendar_synced, created_at
            FROM tasks
            WHERE calendar_synced = 0 AND status != 'completed'
            ORDER BY created_at
            """
        ).fetchall()


def mark_synced(task_id):
    with _connect() as conn:
        conn.execute("UPDATE tasks SET calendar_synced = 1 WHERE id = ?", (task_id,))


def format_tasks_for_ai():
    tasks = get_all_tasks()
    if not tasks:
        return "No current tasks."

    lines = []
    for task in tasks:
        lines.append(
            "Task: {title} | Start: {start} | Deadline: {deadline} | Status: {status}".format(
                title=task["title"],
                start=task["start_date"] or "N/A",
                deadline=task["deadline"] or "N/A",
                status=task["status"] or "pending",
            )
        )
    return "\n".join(lines)
