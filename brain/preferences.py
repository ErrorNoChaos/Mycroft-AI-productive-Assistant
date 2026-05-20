import json
import os
import re

from config.settings import PREFERENCES_PATH

DEFAULT_PREFERENCES = {
    "style_rules": [],
    "phrase_replacements": [],
}


def load_preferences():
    if not os.path.exists(PREFERENCES_PATH):
        save_preferences(DEFAULT_PREFERENCES.copy())
        return DEFAULT_PREFERENCES.copy()

    try:
        with open(PREFERENCES_PATH, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                save_preferences(DEFAULT_PREFERENCES.copy())
                return DEFAULT_PREFERENCES.copy()
            data = json.loads(content)
    except (json.JSONDecodeError, OSError):
        data = DEFAULT_PREFERENCES.copy()

    data.setdefault("style_rules", [])
    data.setdefault("phrase_replacements", [])
    return data


def save_preferences(preferences):
    os.makedirs(os.path.dirname(PREFERENCES_PATH), exist_ok=True)
    with open(PREFERENCES_PATH, "w", encoding="utf-8") as f:
        json.dump(preferences, f, indent=2)


def add_style_rule(rule):
    preferences = load_preferences()
    rule = str(rule or "").strip()
    if rule and rule not in preferences["style_rules"]:
        preferences["style_rules"].append(rule)
        save_preferences(preferences)


def add_phrase_replacement(old, new):
    preferences = load_preferences()
    old = str(old or "").strip()
    new = str(new or "").strip()
    if not old or not new:
        return

    preferences["phrase_replacements"] = [
        item for item in preferences["phrase_replacements"] if item.get("old", "").lower() != old.lower()
    ]
    preferences["phrase_replacements"].append({"old": old, "new": new})
    save_preferences(preferences)


def apply_phrase_replacements(text):
    result = str(text or "")
    for item in load_preferences().get("phrase_replacements", []):
        old = item.get("old", "")
        new = item.get("new", "")
        if old and new:
            result = re.sub(re.escape(old), new, result, flags=re.IGNORECASE)
    return result


def format_preferences_for_prompt():
    preferences = load_preferences()
    lines = []
    for rule in preferences.get("style_rules", []):
        lines.append(f"- {rule}")
    for item in preferences.get("phrase_replacements", []):
        old = item.get("old", "")
        new = item.get("new", "")
        if old and new:
            lines.append(f'- If you would say "{old}", say "{new}" instead.')
    return "\n".join(lines) if lines else "No saved speaking preferences."
