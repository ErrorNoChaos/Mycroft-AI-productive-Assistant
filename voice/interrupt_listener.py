import re
import threading
import time

import numpy as np
import sounddevice as sd

from config.settings import SAMPLE_RATE, SILENCE_THRESHOLD
from voice.audio_state import request_conversation_exit
from voice.transcriber import transcribe_audio

EXIT_PHRASES = {
    "bye",
    "goodbye",
    "okay bye",
    "ok bye",
    "thats all",
    "that is all",
    "exit",
}

STOP_PHRASES = {
    "stop",
    "stop it",
    "please stop",
    "mycroft stop",
    "hey mycroft stop",
    "pause",
    "wait",
    "hold on",
    "okay bye",
    "ok bye",
    "bye",
    "goodbye",
}


def _normalized(text):
    normalized = re.sub(r"[^a-z\s]", "", (text or "").lower()).strip()
    return re.sub(r"\s+", " ", normalized)


def _is_exit_command(text):
    normalized = _normalized(text)
    return normalized in EXIT_PHRASES


def _is_stop_command(text):
    normalized = _normalized(text)
    if normalized in STOP_PHRASES:
        return True

    words = normalized.split()
    return "stop" in words and len(words) <= 4


def start_interrupt_monitor(should_listen, interrupt_callback):
    def monitor():
        chunk_duration = 0.12
        chunk_size = int(SAMPLE_RATE * chunk_duration)
        silence_limit = 0.35
        max_phrase_seconds = 2.0

        try:
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=chunk_size,
            ) as stream:
                while should_listen():
                    frames = []
                    speech_started = False
                    speech_at = None
                    silence_at = None

                    while should_listen():
                        audio, _ = stream.read(chunk_size)
                        chunk = audio.flatten()
                        amplitude = float(np.abs(chunk).mean())
                        peak = float(np.abs(chunk).max())
                        speech_detected = amplitude > SILENCE_THRESHOLD or peak > SILENCE_THRESHOLD * 4

                        if speech_detected:
                            if not speech_started:
                                speech_started = True
                                speech_at = time.time()
                            silence_at = None
                            frames.append(chunk)
                        elif speech_started:
                            frames.append(chunk)
                            if silence_at is None:
                                silence_at = time.time()
                            if time.time() - silence_at >= silence_limit:
                                break

                        if speech_started and speech_at and time.time() - speech_at >= max_phrase_seconds:
                            break

                    if not frames:
                        continue

                    text = transcribe_audio(np.concatenate(frames).astype(np.float32))
                    if _is_exit_command(text):
                        request_conversation_exit()
                    if _is_stop_command(text):
                        print("\n⚡ Interrupted!")
                        interrupt_callback()
                        break
        except Exception as e:
            print(f"⚠️ Interrupt listener unavailable: {e}")

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    return thread
