import threading

import pytest

from market_bot.audio import SimSpeech, Speech
from market_bot.config import AudioConfig
from market_bot.speech_timing import SpeechTimeline


class FakeProcess:
    def __init__(self):
        self.returncode = None
        self.terminated = False
        self.stdout = self.stderr = None

    def poll(self):
        return None if self.returncode is None else self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


def make_speech():
    speech = Speech.__new__(Speech)
    speech.card = "TestCard"
    speech.config = AudioConfig()
    speech._timelines = {}
    return speech


def test_speech_play_callback_after_launch_and_cleanup(monkeypatch):
    monkeypatch.setattr("market_bot.audio.subprocess.run", lambda *a, **k: None)
    proc = FakeProcess()
    launched = []
    monkeypatch.setattr(
        "market_bot.audio.subprocess.Popen", lambda command: launched.append(command) or proc
    )
    speech = make_speech()
    cancelled = threading.Event()
    cancelled.set()
    called = []
    speech.play("clip.wav", cancelled, lambda: None, called.append)
    assert not launched and not called

    cancelled.clear()

    def callback(timestamp):
        called.append(timestamp)
        raise RuntimeError("callback failed")

    with pytest.raises(RuntimeError, match="callback failed"):
        speech.play("clip.wav", cancelled, lambda: None, callback)
    assert len(launched) == 1
    assert len(called) == 1
    assert proc.terminated


def test_sim_speech_timeline_and_on_start(monkeypatch):
    speech = SimSpeech()
    timeline = speech.timeline("one two three")
    assert timeline == SpeechTimeline(1.5, ((0.0, 1.5),))
    monkeypatch.setattr(speech, "timeline", lambda prepared: SpeechTimeline(0, ()))
    cancelled = threading.Event()
    cancelled.set()
    called = []
    speech.play("hello", cancelled, lambda: None, called.append)
    assert called == []
    cancelled.clear()
    speech.play("hello", cancelled, lambda: None, called.append)
    assert len(called) == 1
    assert isinstance(called[0], float)


def test_speech_timeline_cache_invalidates_replacement(tmp_path, monkeypatch):
    path = tmp_path / "cached.wav"
    path.write_bytes(b"one")
    speech = make_speech()
    results = iter([SpeechTimeline(1, ()), SpeechTimeline(2, ((0.1, 1.9),))])
    calls = []

    def analyze(target):
        calls.append(target)
        return next(results)

    monkeypatch.setattr("market_bot.audio.analyze_wav", analyze)
    assert speech.timeline(path).duration == 1
    assert speech.timeline(path).duration == 1
    path.write_bytes(b"replacement is bigger")
    assert speech.timeline(path).duration == 2
    assert len(calls) == 2
