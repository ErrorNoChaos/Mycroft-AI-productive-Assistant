import threading

from faster_whisper import WhisperModel

from config.settings import WHISPER_MODEL

_model = None
_lock = threading.Lock()


def _load_model():
    global _model
    if _model is None:
        _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


def transcribe_audio(audio):
    with _lock:
        model = _load_model()
        segments, _ = model.transcribe(audio, language="en", vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()
