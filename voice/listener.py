import time

import numpy as np
import sounddevice as sd

from config.settings import MIN_SPEECH_DURATION, SAMPLE_RATE, SILENCE_DURATION, SILENCE_THRESHOLD
from voice import speaker
from voice.transcriber import transcribe_audio


def _record_audio():
    chunk_duration = 0.25
    chunk_size = int(SAMPLE_RATE * chunk_duration)
    speech_threshold = SILENCE_THRESHOLD
    peak_threshold = speech_threshold * 4
    frames = []
    speech_started = False
    speech_start = None
    silence_start = None
    no_speech_start = time.time()

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=chunk_size) as stream:
        while True:
            audio, _ = stream.read(chunk_size)
            chunk = audio.flatten()
            amplitude = float(np.abs(chunk).mean())
            peak = float(np.abs(chunk).max())
            speech_detected = amplitude > speech_threshold or peak > peak_threshold
            print(f"🔊 Amplitude: {amplitude:.5f} | Peak: {peak:.5f}", end="\r")

            if speaker.is_speaking and speech_detected:
                speaker.interrupt()
                print("\n⚡ Interrupted!")

            if speaker.is_speaking:
                time.sleep(0.05)
                continue

            if speech_detected:
                if not speech_started:
                    speech_started = True
                    speech_start = time.time()
                silence_start = None
                frames.append(chunk)
            elif speech_started:
                frames.append(chunk)
                if silence_start is None:
                    silence_start = time.time()
                if time.time() - silence_start >= SILENCE_DURATION:
                    break
            elif time.time() - no_speech_start >= 10:
                print("\n⏰ No speech detected, timing out.")
                return None

    if not frames or speech_start is None:
        return None

    if time.time() - speech_start < MIN_SPEECH_DURATION:
        return None

    return np.concatenate(frames).astype(np.float32)


def listen():
    while speaker.is_speaking:
        time.sleep(0.05)

    audio = _record_audio()
    if audio is None:
        return None

    text = transcribe_audio(audio)
    if text:
        print(f"\nYou: {text}")
    return text or None
