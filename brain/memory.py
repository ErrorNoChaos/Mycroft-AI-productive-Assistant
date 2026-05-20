import json
import os

from config.settings import MAX_MEMORY_MESSAGES, MEMORY_PATH


def load_memory():
    if not os.path.exists(MEMORY_PATH):
        save_memory([])
        return []

    try:
        with open(MEMORY_PATH, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                save_memory([])
                return []
            return json.loads(content)
    except (json.JSONDecodeError, OSError):
        save_memory([])
        return []


def save_memory(messages):
    os.makedirs(os.path.dirname(MEMORY_PATH), exist_ok=True)
    with open(MEMORY_PATH, "w", encoding="utf-8") as f:
        json.dump(messages[-MAX_MEMORY_MESSAGES:], f, indent=2)


def add_message(role, content):
    messages = load_memory()
    messages.append({"role": role, "content": content})
    save_memory(messages)


def clear_memory():
    save_memory([])
