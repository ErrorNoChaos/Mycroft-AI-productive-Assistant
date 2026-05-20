import threading

from flask import Flask, jsonify, render_template

from config.settings import DASHBOARD_PORT
from tasks.note_manager import get_all_notes
from tasks.reminder_manager import get_due_reminders
from tasks.task_manager import get_all_tasks

app = Flask(__name__)


def _rows_to_dicts(rows):
    return [dict(row) for row in rows]


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/tasks")
def api_tasks():
    return jsonify(_rows_to_dicts(get_all_tasks()))


@app.get("/api/notes")
def api_notes():
    return jsonify(_rows_to_dicts(get_all_notes()))


@app.get("/api/reminders")
def api_reminders():
    return jsonify(_rows_to_dicts(get_due_reminders()))


def start_dashboard():
    thread = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=DASHBOARD_PORT, debug=False, use_reloader=False),
        daemon=True,
    )
    thread.start()
    return thread
