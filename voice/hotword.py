import threading
import time

import numpy as np
import openwakeword
import sounddevice as sd
from openwakeword.model import Model

from config.settings import SAMPLE_RATE, WAKE_WORD_COOLDOWN, WAKE_WORD_MODEL, WAKE_WORD_THRESHOLD
from voice.audio_state import is_hotword_paused

openwakeword.utils.download_models()
model = Model(wakeword_models=[WAKE_WORD_MODEL], inference_framework="onnx")

_last_trigger = 0
COOLDOWN_SECONDS = WAKE_WORD_COOLDOWN


def start_hotword_listener(on_detect_callback):
    def listen_loop():
        global _last_trigger
        print("✅ Hotword listener active -- say 'Hey Mycroft' to trigger")
        chunk_size = 1280
        while True:
            if is_hotword_paused():
                time.sleep(0.1)
                continue

            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=chunk_size,
                ) as stream:
                    while not is_hotword_paused():
                        audio, _ = stream.read(chunk_size)
                        audio_np = np.asarray(audio).flatten()
                        prediction = model.predict(audio_np)
                        for wake_word, score in prediction.items():
                            if score > WAKE_WORD_THRESHOLD:
                                now = time.time()
                                if now - _last_trigger > COOLDOWN_SECONDS:
                                    _last_trigger = now
                                    print(f"🎯 Wake word detected! ({score:.2f})")
                                    threading.Thread(target=on_detect_callback, daemon=True).start()
            except Exception as e:
                print(f"⚠️ Hotword microphone error: {e}")
                print("⚠️ Check System Settings > Privacy & Security > Microphone for Terminal, iTerm, or Python.")
                time.sleep(2)

    threading.Thread(target=listen_loop, daemon=True).start()
