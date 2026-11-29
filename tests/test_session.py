import threading
from types import SimpleNamespace

import pytest

from market_bot.app import session, startup_required
from market_bot.config import RobotConfig
from market_bot.responses import Response


class FakeAnimation:
    def __init__(self, events):
        self.events = events

    def check(self):
        pass

    def set_mode(self, mode):
        self.events.append(mode)

    def wait(self, cancelled):
        return not cancelled.is_set()


class FakeRecognition:
    def __init__(self, events, wake="", question="positioning"):
        self.events, self.wake, self.answer = events, wake, question
        self.paused = True

    def start(self):
        self.events.append("mic started")

    def resume(self, phase="wake"):
        self.paused = False
        self.events.append("capture enabled")

    def pause(self):
        self.paused = True
        self.events.append("capture paused")

    def wait_wake(self, stop, check):
        return self.wake

    def question(self, stop, check):
        return self.answer


def exercise(
    wake="",
    question="positioning",
    playback_error=False,
    cancelled_during_wake=False,
    cancelled_during_playback=False,
    events=None,
):
    config = RobotConfig()
    events = [] if events is None else events
    recognition = FakeRecognition(events, wake, question)
    animation = FakeAnimation(events)
    cancelled = threading.Event()
    if cancelled_during_wake:

        def wait(stop):
            stop.set()
            return False

        animation.wait = wait

    def prepare(text):
        assert recognition.paused
        events.append("prepare")
        return text

    def play(prepared, stop, check):
        assert recognition.paused
        events.append("play")
        if playback_error:
            raise RuntimeError("speaker failed")
        if cancelled_during_playback:
            stop.set()

    bank = SimpleNamespace(
        choose=lambda text: Response("category", "positioning", text),
        mark_spoken=lambda response: events.append("recorded spoken"),
    )
    speech = SimpleNamespace(prepare=prepare, play=play)
    try:
        session(config, bank, animation, speech, recognition, cancelled, once=True)
    finally:
        assert recognition.paused
    return events


def test_one_question_and_animation_spans_playback():
    events = exercise()
    assert events.count("wake") == events.count("play") == 1
    assert events.index("talking") < events.index("play") < events.index("settle")
    assert events.count("capture enabled") == 2
    assert events.index("play") < events.index("recorded spoken") < events.index("settle")


def test_wake_and_question_in_same_utterance_does_not_relisten():
    events = exercise(wake="tell me about positioning")
    assert events.count("capture enabled") == 1
    assert events.count("play") == 1


def test_silence_and_cancel_do_not_speak():
    assert "play" not in exercise(question=None)
    assert "play" not in exercise(cancelled_during_wake=True)


def test_playback_error_propagates_for_service_recovery():
    events = []
    with pytest.raises(RuntimeError, match="speaker failed"):
        exercise(playback_error=True, events=events)
    assert "recorded spoken" not in events


def test_cancelled_playback_does_not_consume_a_phrase():
    events = exercise(cancelled_during_playback=True)
    assert "play" in events
    assert "recorded spoken" not in events


def test_startup_marker_is_specific_to_current_boot(tmp_path):
    marker = tmp_path / "boot"
    assert startup_required(marker, "a")
    marker.write_text("a")
    assert not startup_required(marker, "a")
    assert startup_required(marker, "b")
    assert startup_required(marker, None)
