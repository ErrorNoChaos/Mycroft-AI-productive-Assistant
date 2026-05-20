import os
import re
import tempfile
import time
from datetime import datetime

import pygame
from TTS.api import TTS

from config.settings import TTS_MODEL, TTS_SPEAKER
from brain.preferences import apply_phrase_replacements
from voice.audio_state import pause_hotword, resume_hotword
from voice.interrupt_listener import start_interrupt_monitor

is_speaking = False
stop_speaking = False
_tts = None


def _load_tts():
    global _tts
    if _tts is None:
        _tts = TTS(TTS_MODEL)
    return _tts


def interrupt():
    global stop_speaking
    stop_speaking = True

    try:
        pygame.mixer.music.stop()
    except Exception:
        pass


def _ordinal(n: int) -> str:
    """
    Converts:
    1 -> 1st
    2 -> 2nd
    3 -> 3rd
    """

    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {
            1: "st",
            2: "nd",
            3: "rd"
        }.get(n % 10, "th")

    return f"{n}{suffix}"


def _humanize_dates(text: str) -> str:
    """
    Converts machine-readable dates into natural speech.

    Examples:
    2026-05-14 -> 14th of May
    14.05.2026 -> 14th of May
    14/05/2026 -> 14th of May
    """

    # YYYY-MM-DD
    def replace_yyyy_mm_dd(match):
        year, month, day = match.groups()

        dt = datetime.strptime(
            f"{year}-{month}-{day}",
            "%Y-%m-%d"
        )

        return f"{_ordinal(dt.day)} of {dt.strftime('%B')}"

    # DD.MM.YYYY or DD/MM/YYYY
    def replace_dd_mm_yyyy(match):
        day, month, year = match.groups()

        dt = datetime.strptime(
            f"{day}-{month}-{year}",
            "%d-%m-%Y"
        )

        return f"{_ordinal(dt.day)} of {dt.strftime('%B')}"

    # Convert YYYY-MM-DD
    text = re.sub(
        r"\b(\d{4})-(\d{2})-(\d{2})\b",
        replace_yyyy_mm_dd,
        text
    )

    # Convert DD.MM.YYYY and DD/MM/YYYY
    text = re.sub(
        r"\b(\d{2})[./](\d{2})[./](\d{4})\b",
        replace_dd_mm_yyyy,
        text
    )

    return text


def _prepare_spoken_text(text):
    text = re.sub(r"<\|.*?\|>", "", str(text or ""))
    text = re.sub(r"\nACTION:.*", "", text, flags=re.DOTALL)

    # IMPORTANT:
    # Humanize dates BEFORE removing '-'
    text = _humanize_dates(text)

    text = re.sub(r"[*_`#>-]", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    return apply_phrase_replacements(text)


def speak(text):
    global is_speaking, stop_speaking

    text = _prepare_spoken_text(text)

    if not text or not text.strip():
        return

    print(f"Mycroft: {text}")

    is_speaking = True
    stop_speaking = False
    wav_path = None

    try:
        pause_hotword()
        time.sleep(0.15)

        tts = _load_tts()

        fd, wav_path = tempfile.mkstemp(
            suffix=".wav",
            prefix="mycroft_"
        )

        os.close(fd)

        tts.tts_to_file(
            text=text,
            speaker=TTS_SPEAKER,
            file_path=wav_path,
            split_sentences=True
        )

        if not pygame.mixer.get_init():
            pygame.mixer.init()

        pygame.mixer.music.load(wav_path)
        pygame.mixer.music.play()

        start_interrupt_monitor(
            lambda: is_speaking and not stop_speaking,
            interrupt
        )

        while pygame.mixer.music.get_busy():
            if stop_speaking:
                pygame.mixer.music.stop()
                break

            time.sleep(0.05)

    except Exception as e:
        print(f"❌ TTS error: {e}")

    finally:
        is_speaking = False
        stop_speaking = False

        resume_hotword()

        if wav_path and os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass