import threading

_lock = threading.Lock()
_hotword_pause_count = 0
_conversation_exit_requested = False


def pause_hotword():
    global _hotword_pause_count
    with _lock:
        _hotword_pause_count += 1


def resume_hotword():
    global _hotword_pause_count
    with _lock:
        _hotword_pause_count = max(0, _hotword_pause_count - 1)


def is_hotword_paused():
    with _lock:
        return _hotword_pause_count > 0


def request_conversation_exit():
    global _conversation_exit_requested
    with _lock:
        _conversation_exit_requested = True


def consume_conversation_exit():
    global _conversation_exit_requested
    with _lock:
        requested = _conversation_exit_requested
        _conversation_exit_requested = False
        return requested
