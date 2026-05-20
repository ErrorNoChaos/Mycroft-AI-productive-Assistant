import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Trigger
TRIGGER_MODE = "both"
HOTKEY_COMBO = "<ctrl>+<shift>+a"
WAKE_WORD_MODEL = "hey_mycroft_v0.1"
WAKE_WORD_THRESHOLD = 0.7
WAKE_WORD_COOLDOWN = 8

# AI Model -- local path on this Mac
MLX_MODEL_PATH = "/Users/mac/.cache/huggingface/hub/mlx-community/Llama-3.2-3B-Instruct-4bit"
MAX_MEMORY_MESSAGES = 20

# Voice
WHISPER_MODEL = "base"
TTS_MODEL = "tts_models/en/vctk/vits"
TTS_SPEAKER = "p225"

# Schedule
MORNING_CHECKIN_TIME = "08:00"
EVENING_REVIEW_TIME = "21:00"

# Paths
DB_PATH = os.path.join(BASE_DIR, "data", "mycroft.db")
MEMORY_PATH = os.path.join(BASE_DIR, "data", "memory.json")
PREFERENCES_PATH = os.path.join(BASE_DIR, "data", "preferences.json")

# Google Calendar
USE_GOOGLE_CALENDAR = True
GOOGLE_CREDENTIALS_PATH = os.path.join(BASE_DIR, "config", "credentials.json")
GOOGLE_TOKEN_PATH = os.path.join(BASE_DIR, "config", "token.json")

# Dashboard
DASHBOARD_PORT = 5001

# Audio
SAMPLE_RATE = 16000
SILENCE_THRESHOLD = 0.004
SILENCE_DURATION = 1.0
MIN_SPEECH_DURATION = 0.2
