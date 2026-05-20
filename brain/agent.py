import json
import re
import traceback
from datetime import date, datetime, timedelta

import mlx.core as mx
from mlx_lm import generate, load

from brain.memory import add_message, load_memory
from brain.preferences import add_phrase_replacement, add_style_rule, format_preferences_for_prompt
from brain.prompts import EVENING_PROMPT, MORNING_PROMPT, SYSTEM_PROMPT
from cal.google_cal import delete_calendar_event, rename_calendar_event, try_sync
from config.settings import MLX_MODEL_PATH
from tasks.note_manager import add_note, delete_note, get_all_notes
from tasks.reminder_manager import add_reminder, delete_reminder
from tasks.task_manager import (
    add_task,
    complete_task,
    delete_task,
    format_tasks_for_ai,
    get_all_tasks,
    get_todays_tasks,
    rename_task,
)

_model = None
_tokenizer = None
_pending_action = None
_task_draft = None

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "twenty": 20,
}

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _load_model():
    global _model, _tokenizer
    if _model is None or _tokenizer is None:
        _model, _tokenizer = load(MLX_MODEL_PATH)
    return _model, _tokenizer


def _chat_prompt(system, message):
    return (
        "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
        f"{system}<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
        f"{message}<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
    )


def _conversation_history():
    history = load_memory()[-10:]
    if not history:
        return ""
    return "\n".join(f"{m['role']}: {m['content']}" for m in history)


def build_prompt(user_message):
    tasks = format_tasks_for_ai()
    history = _conversation_history()
    preferences = format_preferences_for_prompt()
    system = f"{SYSTEM_PROMPT}\n\nSaved speaking preferences:\n{preferences}\n\nCurrent tasks:\n{tasks}"
    message = f"Recent conversation:\n{history}\n\nFahad said: {user_message}"
    return _chat_prompt(system, message)


def _clean_generated(text):
    text = str(text or "")
    text = re.sub(r"<\|.*?\|>", "", text)
    text = re.sub(r"\nACTION:.*", "", text, flags=re.DOTALL).strip()
    return text


def _clean_intent(text):
    text = str(text or "").strip()
    text = re.sub(r"<\|.*?\|>", "", text).strip()
    return text.splitlines()[0].strip() if text else "NONE"


def _normalize_text(text):
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def extract_structured_data(user_message):
    mx.set_default_device(mx.gpu)
    model, tokenizer = _load_model()
    today = date.today().isoformat()
    prompt = _chat_prompt(
        "You extract structured assistant actions. Never say yes/no yourself. If the user is asking to add, change, complete, or delete something, output the matching action. Otherwise output NONE.",
        (
            f"Today is {today}.\n"
            f"Current tasks: {format_tasks_for_ai()}\n"
            f'User said: "{user_message}"\n'
            "Use N/A for any date, time, or day count the user did not explicitly say. Do not guess defaults.\n"
            "Respond with ONLY one of the exact formats above and nothing else:\n"
            "ADD_TASK|title=X|deadline=YYYY-MM-DD|estimated_days=N|start_date=YYYY-MM-DD\n"
            "DELETE_TASK|title=X\n"
            "COMPLETE_TASK|title=X\n"
            "ADD_NOTE|title=X|content=Y\n"
            "ADD_REMINDER|title=X|remind_at=YYYY-MM-DD HH:MM\n"
            "DELETE_NOTE|title=X\n"
            "DELETE_REMINDER|title=X\n"
            "NONE"
        ),
    )
    return _clean_intent(generate(model, tokenizer, prompt=prompt, max_tokens=80, verbose=False))


def _parse_fields(parts):
    data = {}
    for part in parts:
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def _field_action(action, **fields):
    parts = [action]
    for key, value in fields.items():
        parts.append(f'{key}="{str(value).strip()}"')
    return "|".join(parts)


def _action_to_task_draft(action_text):
    parts = [p.strip() for p in action_text.split("|")]
    fields = _parse_fields(parts[1:])
    return {
        "title": fields.get("title", ""),
        "start_date": fields.get("start_date"),
        "deadline": fields.get("deadline"),
        "estimated_days": _int_or_default(fields.get("estimated_days"), 1),
    }


def _task_draft_to_action(draft):
    return _field_action(
        "ADD_TASK",
        title=draft.get("title", ""),
        deadline=draft.get("deadline", ""),
        estimated_days=draft.get("estimated_days", 1),
        start_date=draft.get("start_date", ""),
    )


def _strip_filler_title(title):
    title = re.sub(r"^(?:the\s+)?(?:task|event|calendar\s+event)\s+", "", str(title or ""), flags=re.IGNORECASE)
    return title.strip(" ,.;\"'")


def _extract_self_update_action(user_message):
    text = str(user_message or "").strip()
    patterns = [
        r"(?:don't|dont|do not)\s+say\s+(.+?)\s+(?:say|tell me|use)\s+(.+)$",
        r"instead\s+of\s+saying\s+(.+?)\s+(?:say|tell me|use)\s+(.+)$",
        r"when\s+you\s+say\s+(.+?)\s+(?:say|tell me|use)\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            old = match.group(1).strip(" ,.;\"'")
            new = match.group(2).strip(" ,.;\"'")
            if old and new:
                return _field_action("ADD_PHRASE_REPLACEMENT", old=old, new=new)

    rule_patterns = [
        r"(?:from now on|always|please)\s+(.+)$",
        r"(?:don't|dont|do not)\s+(.+)$",
    ]
    lowered = text.lower()
    if any(word in lowered for word in ("say", "sound", "call me", "respond", "talk", "speak")):
        for pattern in rule_patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                rule = match.group(1).strip(" ,.;\"'")
                if rule:
                    return _field_action("ADD_STYLE_RULE", rule=rule)
    return None

def _extract_scoped_delete_action(user_message):
    text = str(user_message or "").strip()
    lowered = text.lower()

    delete_words = {
        "delete",
        "remove",
        "cancel",
        "erase",
    }

    if not any(word in lowered for word in delete_words):
        return None

    # ---------------------------------------------------
    # DELETE FROM GOOGLE CALENDAR ONLY
    # ---------------------------------------------------

    calendar_match = re.search(
        r"(?:delete|remove|cancel|erase)\s+(.+?)\s+from\s+(?:the\s+)?(?:google\s+)?calendar(?:\s+only)?(?:\s+inside\s+.+)?$",
        text,
        flags=re.IGNORECASE,
    )

    if calendar_match:
        title = _strip_filler_title(calendar_match.group(1))

        if title:
            return _field_action(
                "DELETE_CALENDAR_EVENT",
                title=title
            )

    # ---------------------------------------------------
    # DELETE FROM DATABASE ONLY
    # ---------------------------------------------------

    db_match = re.search(
        r"(?:delete|remove|cancel|erase)\s+(.+?)\s+from\s+(?:the\s+)?(?:db|database)(?:\s+only)?(?:\s+inside\s+.+)?$",
        text,
        flags=re.IGNORECASE,
    )

    if db_match:
        title = _strip_filler_title(db_match.group(1))

        if title:
            return _field_action(
                "DELETE_TASK_DB_ONLY",
                title=title
            )

    # ---------------------------------------------------
    # DATABASE ONLY SHORTCUTS
    # ---------------------------------------------------

    if (
        ("database only" in lowered or "db only" in lowered)
        and any(word in lowered for word in ("task", "tasks"))
    ):
        title = re.sub(
            r"\b(?:delete|remove|cancel|erase|from|the|task|tasks|database|db|only)\b",
            "",
            text,
            flags=re.IGNORECASE,
        )

        title = _strip_filler_title(title)

        if title:
            return _field_action(
                "DELETE_TASK_DB_ONLY",
                title=title
            )

    # ---------------------------------------------------
    # CALENDAR ONLY SHORTCUTS
    # ---------------------------------------------------

    if (
        ("calendar only" in lowered or "google calendar only" in lowered)
        and any(word in lowered for word in ("task", "event"))
    ):
        title = re.sub(
            r"\b(?:delete|remove|cancel|erase|from|the|task|tasks|event|calendar|google|only)\b",
            "",
            text,
            flags=re.IGNORECASE,
        )

        title = _strip_filler_title(title)

        if title:
            return _field_action(
                "DELETE_CALENDAR_EVENT",
                title=title
            )

    # ---------------------------------------------------
    # NORMAL TASK DELETION
    # ---------------------------------------------------

    patterns = [
        # delete gym
        r"(?:delete|remove|cancel|erase)\s+(.+)$",

        # delete my gym task
        r"(?:delete|remove|cancel|erase)\s+(?:my\s+)?(.+?)\s+task$",

        # delete the task called gym
        r"(?:delete|remove|cancel|erase)\s+(?:the\s+)?task\s+(?:called\s+)?(.+)$",

        # cancel the gym task
        r"(?:cancel)\s+(?:the\s+)?(.+?)\s+task$",
    ]

    for pattern in patterns:
        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE,
        )

        if not match:
            continue

        title = _strip_filler_title(match.group(1))

        if not title:
            continue

        blacklist = {
            "task",
            "tasks",
            "calendar",
            "database",
            "db",
        }

        if title.lower() in blacklist:
            continue

        return _field_action(
            "DELETE_TASK",
            title=title
        )

    return None


def _extract_new_title(user_message):
    text = str(user_message or "").strip()
    patterns = [
        r"(?:change|rename|update)\s+(?:the\s+)?(?:task\s+)?(?:name|title)\s+(?:to|as)\s+(.+)$",
        r"(?:change|rename|update)\s+(?:it|this|that)\s+(?:to|as)\s+(.+)$",
        r"(?:call|name)\s+(?:it|this|that)\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return _strip_filler_title(match.group(1))
    return None


def _looks_like_current_task_edit(user_message):
    text = _normalize_text(user_message)
    keywords = {
        "change",
        "update",
        "rename",
        "make",
        "set",
        "call",
        "name",
        "actually",
        "instead",
        "rather",
        "not",
        "wrong",
        "fix",
        "edit",
    }
    return any(re.search(rf"\b{word}\b", text) for word in keywords)


def _extract_json_object(text):
    match = re.search(r"\{.*\}", str(text or ""), flags=re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _normalized_task_from_model(data, current):
    result = dict(current)
    if not isinstance(data, dict):
        return result

    if data.get("title") and str(data["title"]).upper() not in {"N/A", "NONE", "NULL"}:
        result["title"] = str(data["title"]).strip()

    if data.get("start_date"):
        parsed = _parse_date(data["start_date"])
        if parsed:
            result["start_date"] = parsed

    if data.get("deadline"):
        parsed = _parse_date(data["deadline"])
        if parsed:
            result["deadline"] = parsed

    if data.get("estimated_days"):
        days = _parse_duration_days(str(data["estimated_days"]))
        if days:
            result["estimated_days"] = days

    return result


def _llm_update_current_task(current, user_message):
    mx.set_default_device(mx.gpu)
    model, tokenizer = _load_model()
    today = date.today().isoformat()
    prompt = _chat_prompt(
        "You update a task object from a user's correction. Return JSON only. Copy unchanged fields exactly.",
        (
            f"Today is {today}.\n"
            f"Current task JSON: {json.dumps(current)}\n"
            f'User correction: "{user_message}"\n'
            "Return only JSON with keys title, start_date, deadline, estimated_days.\n"
            "Dates must be YYYY-MM-DD when changed. estimated_days must be an integer when changed.\n"
            "If a field is unchanged, copy the current value exactly."
        ),
    )
    raw = generate(model, tokenizer, prompt=prompt, max_tokens=120, verbose=False)
    print(f"🛠️ EDIT RAW: {raw}")
    return _normalized_task_from_model(_extract_json_object(raw), current)


def _apply_generic_task_edit(current, user_message):
    updated = _llm_update_current_task(current, user_message)

    # Deterministic slot extraction is a small safety net if the model misses an obvious field.
    slots = _extract_task_slots(user_message)
    for key, value in slots.items():
        updated[key] = value

    new_title = _extract_new_title(user_message)
    if new_title:
        updated["title"] = new_title

    return updated

def _extract_rename_action(user_message):
    text = str(user_message or "").strip()

    patterns = [
        # rename gym to workout
        r"(?:rename|change|update)\s+(.+?)\s+(?:to|as)\s+(.+)$",

        # change the name of gym to workout
        r"(?:change|update)\s+(?:the\s+)?(?:name|title)\s+of\s+(.+?)\s+(?:to|as)\s+(.+)$",

        # change gym name to workout
        r"(?:change|update)\s+(.+?)\s+(?:name|title)\s+(?:to|as)\s+(.+)$",

        # rename my gym task to workout
        r"(?:rename|change)\s+(?:my\s+)?(.+?)\s+task\s+(?:to|as)\s+(.+)$",
    ]

    for pattern in patterns:
        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        old_title = _strip_filler_title(match.group(1))
        new_title = _strip_filler_title(match.group(2))

        if old_title.lower() in {
            "it",
            "this",
            "that",
            "name",
            "title",
        }:
            continue

        if old_title and new_title:
            return _field_action(
                "RENAME_TASK",
                old_title=old_title,
                new_title=new_title,
            )

    return None

def _extract_local_action(user_message):
    return _extract_self_update_action(user_message) or _extract_scoped_delete_action(user_message) or _extract_rename_action(user_message)


def _date_or_default(value, default):
    if not value or value.upper() in {"N/A", "NONE", "NULL"}:
        return default
    try:
        return datetime.fromisoformat(value).date().isoformat()
    except ValueError:
        return default


def _is_missing(value):
    return not value or str(value).strip().upper() in {"N/A", "NONE", "NULL", "MISSING", "UNKNOWN"}


def _parse_date(value):
    text = _normalize_text(value)
    today = date.today()
    if not text:
        return None
    if "today" in text:
        return today.isoformat()
    if "day after tomorrow" in text:
        return (today + timedelta(days=2)).isoformat()
    if "tomorrow" in text:
        return (today + timedelta(days=1)).isoformat()
    if "next week" in text:
        return (today + timedelta(days=7)).isoformat()

    in_days = re.search(r"\bin\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+days?\b", text)
    if in_days:
        amount = NUMBER_WORDS.get(in_days.group(1), None)
        if amount is None:
            amount = int(in_days.group(1))
        return (today + timedelta(days=amount)).isoformat()

    for weekday, weekday_index in WEEKDAYS.items():
        if re.search(rf"\bnext\s+{weekday}\b", text):
            days_ahead = (weekday_index - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            return (today + timedelta(days=days_ahead)).isoformat()
        if re.search(rf"\b(?:this\s+|coming\s+)?{weekday}\b", text):
            days_ahead = (weekday_index - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            return (today + timedelta(days=days_ahead)).isoformat()

    iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
        except ValueError:
            return None

    numeric = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", text)
    if numeric:
        day = int(numeric.group(1))
        month = int(numeric.group(2))
        year = int(numeric.group(3)) if numeric.group(3) else today.year
        if year < 100:
            year += 2000
        try:
            parsed = date(year, month, day)
            if not numeric.group(3) and parsed < today:
                parsed = date(year + 1, month, day)
            return parsed.isoformat()
        except ValueError:
            return None

    day_month = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
        r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"(?:\s+(\d{4}))?\b",
        text,
    )
    if day_month:
        day = int(day_month.group(1))
        month = MONTHS[day_month.group(2)]
        year = int(day_month.group(3)) if day_month.group(3) else today.year
        try:
            parsed = date(year, month, day)
            if not day_month.group(3) and parsed < today:
                parsed = date(year + 1, month, day)
            return parsed.isoformat()
        except ValueError:
            return None

    month_day = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(\d{4}))?\b",
        text,
    )
    if month_day:
        month = MONTHS[month_day.group(1)]
        day = int(month_day.group(2))
        year = int(month_day.group(3)) if month_day.group(3) else today.year
        try:
            parsed = date(year, month, day)
            if not month_day.group(3) and parsed < today:
                parsed = date(year + 1, month, day)
            return parsed.isoformat()
        except ValueError:
            return None

    return None


def _parse_days(value):
    text = _normalize_text(value)
    duration = re.search(r"\b(\d+)\s*(?:day|days)\b", text)
    if duration:
        days = int(duration.group(1))
        return days if days > 0 else None

    for word, number in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\s+(?:day|days)\b", text):
            return number

    match = re.fullmatch(r"\s*(\d+)\s*", text)
    if match:
        days = int(match.group(1))
        return days if days > 0 else None
    for word, number in NUMBER_WORDS.items():
        if re.fullmatch(rf"\s*{word}\s*", text):
            return number
    return None


def _parse_duration_days(value):
    text = _normalize_text(value)
    match = re.search(r"\b(?:take|takes|taking|need|needs|for)\s+(\d+)\s*(?:day|days)?\b", text)
    if match:
        days = int(match.group(1))
        return days if days > 0 else None

    duration = _parse_days(text)
    if duration:
        return duration

    for word, number in NUMBER_WORDS.items():
        if re.search(rf"\b(?:take|takes|taking|need|needs|for)\s+{word}\s*(?:day|days)?\b", text):
            return number
    return None


def _extract_between(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip(" ,.;")
    return None


def _extract_task_slots(text):
    text = _normalize_text(text)
    slots = {}

    start_text = _extract_between(
        text,
        [
            r"\b(?:start|starting|starts|begin|beginning|from)\s+(?:on\s+)?(.+?)(?:\s+(?:to|until|through|till|ending|ends|end|deadline|due|for|and it|and this)|[,.;]|$)",
            r"\b(?:on)\s+(.+?)(?:\s+(?:to|until|through|till|ending|ends|deadline|due|for)|[,.;]|$)",
        ],
    )
    if start_text:
        slots["start_date"] = _parse_date(start_text)

    deadline_text = _extract_between(
        text,
        [
            r"\b(?:to|until|through|till)\s+(.+?)(?:\s+(?:for|and it|and this|it will|itll|it'll|takes|take)|[,.;]|$)",
            r"\b(?:deadline|due|end date|ending|ends|end)\s+(?:is\s+|on\s+)?(.+?)(?:\s+(?:for|and it|and this|it will|itll|it'll|takes|take)|[,.;]|$)",
        ],
    )
    if deadline_text:
        slots["deadline"] = _parse_date(deadline_text)

    days = _parse_duration_days(text)
    if days:
        slots["estimated_days"] = days

    return {key: value for key, value in slots.items() if value}


def _ordinal(day):
    if 10 <= day % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix}"


def _friendly_date(value, include_year=False):
    try:
        parsed = datetime.fromisoformat(value).date()

    except (TypeError, ValueError):
        return "that date"

    text = f"{_ordinal(parsed.day)} of {parsed.strftime('%B')}"

    if include_year or parsed.year != date.today().year:
        text = f"{text} {parsed.year}"

    return text


def _day_phrase(value):
    days = _int_or_default(value, 1)
    return "1 day" if days == 1 else f"{days} days"


def _task_summary(tasks, empty_message):
    if not tasks:
        return empty_message
    names = [task["title"] for task in tasks[:3]]
    if len(tasks) == 1:
        return f'You have "{names[0]}".'
    if len(tasks) <= 3:
        return "You have " + ", ".join(f'"{name}"' for name in names[:-1]) + f', and "{names[-1]}".'
    return "You have " + ", ".join(f'"{name}"' for name in names) + f", plus {len(tasks) - 3} more."


def _handle_quick_queries(user_message):
    text = _normalize_text(user_message)

    if any(phrase in text for phrase in ("today task", "tasks today", "today's task", "todays task")):
        return _task_summary(get_todays_tasks(), "Nothing scheduled for today.")

    if any(phrase in text for phrase in ("my tasks", "all tasks", "current tasks", "pending tasks", "what tasks")):
        return _task_summary(get_all_tasks(), "You do not have any active tasks right now.")

    if any(phrase in text for phrase in ("my notes", "all notes", "what notes", "current notes")):
        notes = get_all_notes()
        if not notes:
            return "You do not have any notes yet."
        names = [note["title"] or "Untitled note" for note in notes[:3]]
        if len(notes) == 1:
            return f'You have one note, "{names[0]}".'
        return "Your newest notes are " + ", ".join(f'"{name}"' for name in names) + "."

    return None


def _datetime_or_default(value):
    if not value or value.upper() in {"N/A", "NONE", "NULL"}:
        return (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, fmt)
            if fmt == "%Y-%m-%d":
                parsed = parsed.replace(hour=9, minute=0)
            return parsed.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")


def _int_or_default(value, default=1):
    try:
        parsed = int(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


def _is_confirmation(text):
    normalized = re.sub(r"[^a-z\s]", "", (text or "").lower()).strip()
    phrases = {
        "yes",
        "yeah",
        "yep",
        "sure",
        "okay",
        "ok",
        "confirm",
        "confirmed",
        "go ahead",
        "do it",
        "save it",
        "delete it",
        "complete it",
        "please do",
        "thats right",
        "that is right",
    }
    return normalized in phrases or normalized.startswith(("yes ", "yeah ", "sure ", "ok "))


def _is_rejection(text):
    normalized = re.sub(r"[^a-z\s]", "", (text or "").lower()).strip()
    phrases = {
        "no",
        "nope",
        "nah",
        "cancel",
        "dont",
        "do not",
        "never mind",
        "nevermind",
        "forget it",
        "not now",
    }
    return normalized in phrases or normalized.startswith(("no ", "cancel "))


def _normalize_extracted(extracted):
    parts = [p.strip() for p in extracted.split("|")]
    action = parts[0].upper()
    fields = _parse_fields(parts[1:])

    if action == "ADD_TASK":
        title = fields.get("title", "").strip()
        if not title:
            return None
        start_date = _parse_date(fields.get("start_date"))
        deadline = _parse_date(fields.get("deadline"))
        estimated_days = _parse_days(fields.get("estimated_days"))
        return (
            f'ADD_TASK|title="{title}"|deadline="{deadline}"|'
            f'estimated_days={estimated_days}|start_date="{start_date}"'
        )

    if action in {"DELETE_TASK", "COMPLETE_TASK", "DELETE_NOTE", "DELETE_REMINDER"}:
        title = fields.get("title", "").strip()
        return f'{action}|title="{title}"' if title else None

    if action == "ADD_NOTE":
        title = fields.get("title", "Untitled note").strip() or "Untitled note"
        content = fields.get("content", "").strip()
        return f'ADD_NOTE|title="{title}"|content="{content}"' if content else None

    if action == "ADD_REMINDER":
        title = fields.get("title", "").strip()
        remind_at = _datetime_or_default(fields.get("remind_at"))
        return f'ADD_REMINDER|title="{title}"|remind_at="{remind_at}"' if title else None

    return None


def _confirmation_question(extracted):
    parts = [p.strip() for p in extracted.split("|")]
    action = parts[0].upper()
    fields = _parse_fields(parts[1:])
    title = fields.get("title", "that").strip()

    if action == "ADD_TASK":
        return (
            f'Got it, I will save "{title}" from {_friendly_date(fields.get("start_date"))} '
            f'to {_friendly_date(fields.get("deadline"))}, for {_day_phrase(fields.get("estimated_days"))}. '
            "Should I update your database and calendar?"
        )

    if action == "DELETE_TASK":
        return f'You sure you want me to delete "{title}" from your database and calendar?'

    if action == "DELETE_TASK_DB_ONLY":
        return f'You sure you want me to delete "{title}" from the database only?'

    if action == "DELETE_CALENDAR_EVENT":
        return f'You sure you want me to delete "{title}" from Google Calendar only?'

    if action == "RENAME_TASK":
        return (
            f'You sure you want me to rename '
            f'"{fields.get("old_title")}" to "{fields.get("new_title")}" '
            f'in the database and calendar?'
        )

    if action == "COMPLETE_TASK":
        return f'You want me to mark "{title}" complete in the database?'

    if action == "ADD_NOTE":
        return f'Got it, should I save the note "{title}"?'

    if action == "ADD_REMINDER":
        remind_at = fields.get("remind_at")

        try:
            parsed = datetime.strptime(remind_at, "%Y-%m-%d %H:%M")

            spoken_time = parsed.strftime("%I:%M %p").lstrip("0")
            spoken_date = f"{_ordinal(parsed.day)} of {parsed.strftime('%B')}"

            spoken = f"{spoken_date} at {spoken_time}"

        except Exception:
            spoken = remind_at

        return (
            f'Got it, should I save the reminder '
            f'"{title}" for {spoken}?'
        )

    if action == "DELETE_NOTE":
        return f'You sure you want me to delete the note "{title}"?'

    if action == "DELETE_REMINDER":
        return f'You sure you want me to delete the reminder "{title}"?'

    if action == "ADD_PHRASE_REPLACEMENT":
        return (
            f'Got it, should I remember to say '
            f'"{fields.get("new")}" instead of "{fields.get("old")}"?'
        )

    if action == "ADD_STYLE_RULE":
        return (
            f'Got it, should I remember this speaking preference: '
            f'"{fields.get("rule")}"?'
        )

    return "Got it, should I save this?"


def _success_message(extracted):
    action = extracted.split("|", 1)[0].upper()
    fields = _parse_fields([p.strip() for p in extracted.split("|")[1:]])
    title = fields.get("title", "that").strip()

    if action == "ADD_TASK":
        return f'Done, I saved "{title}" and synced it to your calendar if you are online.'
    if action == "DELETE_TASK":
        return f'Done, I deleted "{title}" from the database and calendar if it was there.'
    if action == "DELETE_TASK_DB_ONLY":
        return f'Done, I deleted "{title}" from the database only.'
    if action == "DELETE_CALENDAR_EVENT":
        return f'Done, I deleted "{title}" from Google Calendar if it was there.'
    if action == "RENAME_TASK":
        return f'Done, I renamed "{fields.get("old_title")}" to "{fields.get("new_title")}".'
    if action == "COMPLETE_TASK":
        return f'Done, I marked "{title}" complete.'
    if action == "ADD_NOTE":
        return f'Done, I saved the note "{title}".'
    if action == "ADD_REMINDER":
        return f'Done, I saved the reminder "{title}".'
    if action == "DELETE_NOTE":
        return f'Done, I deleted the note "{title}".'
    if action == "DELETE_REMINDER":
        return f'Done, I deleted the reminder "{title}".'
    if action == "ADD_PHRASE_REPLACEMENT":
        return "Done, I updated how I say that."
    if action == "ADD_STYLE_RULE":
        return "Done, I saved that speaking preference."
    return "Done, I updated it."


def _handle_pending_confirmation(user_message):
    global _pending_action
    if not _pending_action:
        return None

    if _is_confirmation(user_message):
        action = _pending_action
        _pending_action = None
        execute_extracted(action)
        return _success_message(action)

    if _is_rejection(user_message):
        _pending_action = None
        return "No worries, I did not change anything."

    return "Just to confirm, should I make that change?"


def _replace_action_field(action_text, field_name, value):
    parts = [p.strip() for p in action_text.split("|")]
    action = parts[0]
    fields = _parse_fields(parts[1:])
    fields[field_name] = value
    return _field_action(action, **fields)


def _handle_pending_edit(user_message):
    global _pending_action
    if not _pending_action:
        return None

    action_name = _pending_action.split("|", 1)[0].strip().upper()
    if action_name != "ADD_TASK":
        return None

    if not _looks_like_current_task_edit(user_message):
        return None

    updated = _apply_generic_task_edit(_action_to_task_draft(_pending_action), user_message)
    _pending_action = _task_draft_to_action(updated)
    return _confirmation_question(_pending_action)


def _task_action_from_draft(draft):
    return (
        f'ADD_TASK|title="{draft["title"]}"|deadline="{draft["deadline"]}"|'
        f'estimated_days={draft["estimated_days"]}|start_date="{draft["start_date"]}"'
    )


def _draft_dates_valid():
    try:
        start = datetime.fromisoformat(_task_draft["start_date"]).date()
        end = datetime.fromisoformat(_task_draft["deadline"]).date()
        return end >= start
    except (KeyError, TypeError, ValueError):
        return True


def _draft_complete():
    return not any(_is_missing(_task_draft.get(field)) for field in ("start_date", "deadline", "estimated_days"))


def _roll_deadline_forward_for_weekday_context(draft, source_text):
    text = _normalize_text(source_text)
    if not any(weekday in text for weekday in WEEKDAYS):
        return
    try:
        start = datetime.fromisoformat(draft["start_date"]).date()
        end = datetime.fromisoformat(draft["deadline"]).date()
    except (KeyError, TypeError, ValueError):
        return

    while end < start:
        end += timedelta(days=7)
    draft["deadline"] = end.isoformat()


def _next_task_prompt():
    if _is_missing(_task_draft.get("start_date")):
        return "When do you want to start it?"
    if _is_missing(_task_draft.get("deadline")):
        return "What is the end date or deadline?"
    if _is_missing(_task_draft.get("estimated_days")):
        return "How many days do you think it will take?"
    if not _draft_dates_valid():
        _task_draft["deadline"] = None
        return "That end date is before the start date. What should the end date be?"

    action = _task_action_from_draft(_task_draft)
    return _confirmation_question(action)


def _start_task_draft_from_action(extracted, source_message=""):
    global _pending_action, _task_draft
    parts = [p.strip() for p in extracted.split("|")]
    fields = _parse_fields(parts[1:])
    title = fields.get("title", "").strip()
    if not title:
        return None

    slots = _extract_task_slots(source_message)

    _task_draft = {
        "title": title,
        "start_date": slots.get("start_date")
        or (None if _is_missing(fields.get("start_date")) else _parse_date(fields.get("start_date"))),
        "deadline": slots.get("deadline")
        or (None if _is_missing(fields.get("deadline")) else _parse_date(fields.get("deadline"))),
        "estimated_days": slots.get("estimated_days")
        or (None if _is_missing(fields.get("estimated_days")) else _parse_duration_days(fields.get("estimated_days"))),
    }

    if _draft_complete():
        _roll_deadline_forward_for_weekday_context(_task_draft, source_message)
        if not _draft_dates_valid():
            _task_draft["deadline"] = None
            return "That end date is before the start date. What should the end date be?"
        _pending_action = _task_action_from_draft(_task_draft)
        _task_draft = None
        return _confirmation_question(_pending_action)
    return _next_task_prompt()


def _handle_task_draft(user_message):
    global _pending_action, _task_draft
    if not _task_draft:
        return None

    if _is_rejection(user_message):
        _task_draft = None
        return "No worries, I did not save anything."

    if _looks_like_current_task_edit(user_message):
        _task_draft = _apply_generic_task_edit(_task_draft, user_message)
        if _draft_complete():
            _roll_deadline_forward_for_weekday_context(_task_draft, user_message)
            if not _draft_dates_valid():
                _task_draft["deadline"] = None
                return "That end date is before the start date. What should the end date be?"
            _pending_action = _task_action_from_draft(_task_draft)
            _task_draft = None
            return _confirmation_question(_pending_action)
        return _next_task_prompt()

    slots = _extract_task_slots(user_message)
    for key, value in slots.items():
        _task_draft[key] = value

    if _is_missing(_task_draft.get("start_date")):
        parsed = _parse_date(user_message)
        if not parsed:
            return "I missed the start date. Say it like 14th May, tomorrow, or 2026-05-14."
        _task_draft["start_date"] = parsed
    elif _is_missing(_task_draft.get("deadline")):
        parsed = _parse_date(user_message)
        if not parsed:
            return "I missed the end date. Say it like 18th May, next week, or 2026-05-18."
        _task_draft["deadline"] = parsed
    elif _is_missing(_task_draft.get("estimated_days")):
        days = _parse_days(user_message)
        if not days:
            return "How many days should I plan for it?"
        _task_draft["estimated_days"] = days

    if _draft_complete():
        _roll_deadline_forward_for_weekday_context(_task_draft, user_message)
        if not _draft_dates_valid():
            _task_draft["deadline"] = None
            return "That end date is before the start date. What should the end date be?"
        _pending_action = _task_action_from_draft(_task_draft)
        _task_draft = None
        return _confirmation_question(_pending_action)

    return _next_task_prompt()


def execute_extracted(extracted):
    try:
        parts = [p.strip() for p in extracted.split("|")]
        action = parts[0].upper()
        fields = _parse_fields(parts[1:])
        today = date.today().isoformat()

        if action == "ADD_TASK":
            title = fields.get("title", "").strip()
            if not title:
                return
            start_date = _date_or_default(fields.get("start_date"), today)
            deadline = _date_or_default(
                fields.get("deadline"),
                (date.today() + timedelta(days=7)).isoformat(),
            )
            estimated_days = _int_or_default(fields.get("estimated_days"), 1)
            add_task(title, deadline, estimated_days, start_date)
            try_sync()
            print(f"✅ Added task: {title}")

        elif action == "DELETE_TASK":
            title = fields.get("title", "").strip()
            if title:
                delete_task(title)
                delete_calendar_event(title)
                print(f"✅ Deleted task: {title}")

        elif action == "DELETE_TASK_DB_ONLY":
            title = fields.get("title", "").strip()
            if title:
                delete_task(title)
                print(f"✅ Deleted task from database only: {title}")

        elif action == "DELETE_CALENDAR_EVENT":
            title = fields.get("title", "").strip()
            if title:
                delete_calendar_event(title)
                print(f"✅ Deleted calendar event only: {title}")

        elif action == "RENAME_TASK":
            old_title = fields.get("old_title", "").strip()
            new_title = fields.get("new_title", "").strip()
            if old_title and new_title:
                rename_task(old_title, new_title)
                rename_calendar_event(old_title, new_title)
                print(f"✅ Renamed task: {old_title} -> {new_title}")

        elif action == "COMPLETE_TASK":
            title = fields.get("title", "").strip()
            if title:
                complete_task(title)
                print(f"✅ Completed task: {title}")

        elif action == "ADD_NOTE":
            title = fields.get("title", "Untitled note").strip() or "Untitled note"
            content = fields.get("content", "").strip()
            if content:
                add_note(title, content)
                print(f"✅ Added note: {title}")

        elif action == "ADD_REMINDER":
            title = fields.get("title", "").strip()
            if title:
                add_reminder(title, _datetime_or_default(fields.get("remind_at")))
                print(f"✅ Added reminder: {title}")

        elif action == "DELETE_NOTE":
            title = fields.get("title", "").strip()
            if title:
                delete_note(title)
                print(f"✅ Deleted note: {title}")

        elif action == "DELETE_REMINDER":
            title = fields.get("title", "").strip()
            if title:
                delete_reminder(title)
                print(f"✅ Deleted reminder: {title}")

        elif action == "ADD_PHRASE_REPLACEMENT":
            old = fields.get("old", "").strip()
            new = fields.get("new", "").strip()
            if old and new:
                add_phrase_replacement(old, new)
                print(f"✅ Added phrase replacement: {old} -> {new}")

        elif action == "ADD_STYLE_RULE":
            rule = fields.get("rule", "").strip()
            if rule:
                add_style_rule(rule)
                print(f"✅ Added style rule: {rule}")
    except Exception as e:
        print(f"❌ execute_extracted error: {e}")
        traceback.print_exc()


def think(user_message):
    global _pending_action
    mx.set_default_device(mx.gpu)
    add_message("user", user_message)

    task_response = _handle_task_draft(user_message)
    if task_response:
        add_message("assistant", task_response)
        return task_response

    pending_edit_response = _handle_pending_edit(user_message)
    if pending_edit_response:
        add_message("assistant", pending_edit_response)
        return pending_edit_response

    pending_response = _handle_pending_confirmation(user_message)
    if pending_response:
        add_message("assistant", pending_response)
        return pending_response

    local_action = _extract_local_action(user_message)
    if local_action:
        _pending_action = local_action
        response = _confirmation_question(local_action)
        add_message("assistant", response)
        return response

    quick_response = _handle_quick_queries(user_message)
    if quick_response:
        add_message("assistant", quick_response)
        return quick_response

    model, tokenizer = _load_model()
    prompt = build_prompt(user_message)
    response = generate(model, tokenizer, prompt=prompt, max_tokens=300, verbose=False)
    print(f"\n🔍 RAW RESPONSE: {response}\n")

    clean = _clean_generated(response)

    try:
        extracted = extract_structured_data(user_message)
        print(f"🎯 INTENT: '{extracted}'")
        extracted = extracted.strip()
        if extracted and extracted not in ["NONE", "None", "none", ""]:
            action_name = extracted.split("|", 1)[0].strip().upper()
            if action_name == "ADD_TASK":
                task_prompt = _start_task_draft_from_action(extracted, user_message)
                if task_prompt:
                    clean = task_prompt
                    print(f"🕒 Task draft started: {_task_draft or _pending_action}")
                else:
                    print("⏭️ Task action was incomplete, waiting for more details.")
            else:
                normalized = _normalize_extracted(extracted)
                if normalized:
                    _pending_action = normalized
                    clean = _confirmation_question(normalized)
                    print(f"🕒 Pending confirmation: {normalized}")
                else:
                    print("⏭️ Action was incomplete, waiting for more details.")
        else:
            print("⏭️ No action to execute.")
    except Exception as e:
        print(f"❌ Intent extraction error: {e}")
        traceback.print_exc()

    add_message("assistant", clean)
    return clean


def morning_briefing():
    mx.set_default_device(mx.gpu)
    model, tokenizer = _load_model()
    prompt = _chat_prompt(MORNING_PROMPT.format(task_data=format_tasks_for_ai()), "Give Fahad his morning briefing.")
    return _clean_generated(generate(model, tokenizer, prompt=prompt, max_tokens=120, verbose=False))


def evening_review():
    mx.set_default_device(mx.gpu)
    model, tokenizer = _load_model()
    prompt = _chat_prompt(EVENING_PROMPT.format(task_data=format_tasks_for_ai()), "Start Fahad's evening review.")
    return _clean_generated(generate(model, tokenizer, prompt=prompt, max_tokens=120, verbose=False))
