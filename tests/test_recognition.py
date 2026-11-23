import threading
from types import SimpleNamespace

from market_bot.config import RobotConfig
from market_bot.recognition import Recognizer


def recognizer():
    instance = object.__new__(Recognizer)
    instance.config = RobotConfig()
    instance.decoder = SimpleNamespace(FinalResult=lambda: '{"text": "positioning"}')
    return instance


def test_wake_preserves_question_after_phrase_and_ignores_other_speech():
    rec = recognizer()
    results = iter([("tell me about pricing", None), ("hello market bot positioning", None)])
    rec._next = lambda: next(results)
    assert rec.wait_wake(threading.Event(), lambda: None) == "positioning"


def test_question_silence_times_out(monkeypatch):
    rec = recognizer()
    rec._next = lambda: (None, "")
    ticks = iter(range(30))
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.question(threading.Event(), lambda: None) is None


def test_long_question_returns_partial_at_duration_limit(monkeypatch):
    rec = recognizer()
    rec._next = lambda: (None, "positioning")
    ticks = iter(range(30))
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.question(threading.Event(), lambda: None) == "positioning"


def test_final_question_returned_immediately():
    rec = recognizer()
    rec._next = lambda: ("who are you", None)
    assert rec.question(threading.Event(), lambda: None) == "who are you"
