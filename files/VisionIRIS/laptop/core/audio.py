"""
audio.py — spoken alerts (pyttsx3). Optional: silently disabled if unavailable.
A fresh engine per utterance avoids the Windows SAPI5 "silent after first alert" bug.
"""
import itertools
import queue
import threading
import time

CRITICAL, WARNING, INFO = 0, 1, 2

try:
    import pyttsx3
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

_q   = queue.PriorityQueue()
_seq = itertools.count()


def _worker():
    try:                                   # Windows COM must be initialised per thread
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass
    while True:
        prio, _, expiry, text = _q.get()
        if time.monotonic() > expiry:      # stale alert — skip, never talk about the past
            continue
        engine = None
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", 170 if prio == CRITICAL else 155)
            engine.setProperty("volume", 1.0)
            engine.say(text)
            engine.runAndWait()
        except Exception as e:
            print(f"[audio] TTS error: {e}")
        finally:
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass


if AVAILABLE:
    threading.Thread(target=_worker, daemon=True, name="tts").start()


def speak(text: str, priority: int = CRITICAL, ttl: float = 3.0):
    if AVAILABLE:
        _q.put((priority, next(_seq), time.monotonic() + ttl, text))


def clear():
    while True:
        try:
            _q.get_nowait()
        except queue.Empty:
            break
