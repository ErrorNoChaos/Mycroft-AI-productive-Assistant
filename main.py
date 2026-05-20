import os
import queue
import re
import sys
import threading
import time

import schedule
from pynput import keyboard

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from brain.agent import evening_review, morning_briefing, think
from cal.google_cal import try_sync
from config.settings import EVENING_REVIEW_TIME, HOTKEY_COMBO, MORNING_CHECKIN_TIME
from dashboard.app import start_dashboard
from data.db_init import init_db
from tasks.reminder_manager import get_due_reminders, mark_reminder_done
from macos_permissions import request_accessibility_permission
from voice.audio_state import consume_conversation_exit, pause_hotword, resume_hotword
from voice.hotword import start_hotword_listener
from voice.listener import listen
from voice.speaker import speak

conversation_queue = queue.Queue()
listener = None
ignore_triggers_until = 0


def queue_conversation_start():
    if time.time() < ignore_triggers_until:
        return
    conversation_queue.put("start")


def mycroft_conversation():
    queue_conversation_start()


def on_activate():
    queue_conversation_start()


hotkey = keyboard.HotKey(
    keyboard.HotKey.parse(HOTKEY_COMBO),
    on_activate,
)


def for_canonical(f):
    return lambda k: f(listener.canonical(k))


def normalize_text(text):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z\s]", "", (text or "").lower())).strip()


def check_reminders():
    for reminder in get_due_reminders():
        speak(f"Hey Fahad, reminder: {reminder['title']}")
        mark_reminder_done(reminder["id"])


def drain_conversation_queue():
    while True:
        try:
            conversation_queue.get_nowait()
        except queue.Empty:
            break


def run_scheduler():
    schedule.every().day.at(MORNING_CHECKIN_TIME).do(lambda: speak(morning_briefing()))
    schedule.every().day.at(EVENING_REVIEW_TIME).do(
        lambda: [speak(evening_review()), conversation_queue.put("start")]
    )
    schedule.every(1).minutes.do(check_reminders)
    schedule.every(30).minutes.do(try_sync)

    while True:
        schedule.run_pending()
        time.sleep(30)


def run_conversation_loop():
    global ignore_triggers_until
    while True:
        try:
            conversation_queue.get(timeout=0.1)
            pause_hotword()
            should_exit = False
            try:
                speak("Yo Fahad, what's up?")
                if consume_conversation_exit():
                    should_exit = True
                while True:
                    try:
                        if should_exit or consume_conversation_exit():
                            should_exit = True
                            break
                        user_input = listen()
                        if not user_input or not user_input.strip():
                            continue

                        normalized = normalize_text(user_input)
                        if normalized in {"stop", "stop it", "please stop", "mycroft stop"}:
                            continue

                        exit_words = ["goodbye", "bye", "okay bye", "ok bye", "that's all", "thats all", "exit"]
                        if any(word in normalized for word in exit_words):
                            should_exit = True
                            break

                        response = think(user_input)
                        if response:
                            speak(response)
                            if consume_conversation_exit():
                                should_exit = True
                                break
                    except Exception as e:
                        print(f"⚠️ Conversation error: {e}")
                        continue
            finally:
                if should_exit:
                    ignore_triggers_until = time.time() + 2
                    drain_conversation_queue()
                resume_hotword()
        except queue.Empty:
            pass


if __name__ == "__main__":
    print("🧠 Starting Mycroft...")
    request_accessibility_permission()
    init_db()
    start_dashboard()
    threading.Thread(target=run_scheduler, daemon=True).start()
    speak("Mycroft is online. Press Control Shift A or say Hey Mycroft to wake me up.")
    start_hotword_listener(mycroft_conversation)
    print("✅ Mycroft running | Ctrl+Shift+A to talk | Dashboard: http://localhost:5001")

    listener = keyboard.Listener(
        on_press=for_canonical(hotkey.press),
        on_release=for_canonical(hotkey.release),
    )
    listener.start()
    run_conversation_loop()
