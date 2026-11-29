import threading
from types import SimpleNamespace

import pytest

from market_bot.animation import Animation
from market_bot.config import RobotConfig
from market_bot.motion import neutral


def test_animation_modes_finish_after_choreography_and_motor_settle(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    config = RobotConfig()
    animation = Animation(config, object(), seed=3)
    animation.set_mode("startup")
    for frame in range(1, 650):
        clock.now = frame / 50
        pose, _, done = animation.frame(clock.now)
        if clock.now < 10:
            assert not done
        if done:
            break
    assert done and clock.now >= 10
    assert pose == pytest.approx(neutral(config), abs=0.1)
    assert animation.mode == "idle"
    animation.set_mode("wake")
    maximum = dict(pose)
    for frame in range(1, 200):
        clock.now = animation.started + frame / 50
        pose, _, done = animation.frame(clock.now)
        maximum = {name: max(maximum[name], value) for name, value in pose.items()}
        if frame < 60:
            assert not done
        if done:
            break
    assert done and maximum["left_arm"] > 115 and maximum["right_arm"] > 115
    assert pose == pytest.approx(neutral(config), abs=0.1)


def test_hardware_failure_is_exposed_and_worker_closes_its_backend():
    closed = threading.Event()

    class BrokenHardware:
        def open(self):
            pass

        def servos(self, pose):
            raise OSError("simulated I2C failure")

        def close(self):
            closed.set()

    animation = Animation(RobotConfig(), BrokenHardware())
    try:
        try:
            animation.start()
        except RuntimeError:
            pass
        assert closed.wait(1)
        with pytest.raises(RuntimeError, match="worker failed"):
            animation.check()
    finally:
        animation.close()


def test_eye_deadlines_are_independent_of_servo_ticks(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    servo_times, eye_times = [], []

    class VirtualStop:
        def is_set(self):
            return clock.now >= 0.305

        def wait(self, duration):
            clock.now += max(duration, 0.000001)

    hardware = SimpleNamespace(
        open=lambda: None,
        close=lambda: None,
        servos=lambda pose: servo_times.append(clock.now),
        eyes=lambda eye: eye_times.append(clock.now),
        pump=lambda: False,
    )
    animation = Animation(RobotConfig(), hardware, seed=7)
    animation.stop = VirtualStop()
    animation._worker()
    animation.check()
    assert eye_times == pytest.approx([i / 20 for i in range(7)], abs=0.00001)
    assert servo_times == pytest.approx([i / 50 for i in range(16)], abs=0.00001)


def test_listening_and_thinking_keep_arms_at_rest(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    config = RobotConfig()
    animation = Animation(config, object(), seed=3)
    for mode in ("listening", "thinking"):
        animation.set_mode(mode)
        for elapsed in (0, 0.1, 0.5, 3, 8):
            clock.now = animation.started + elapsed
            pose, _, done = animation.frame(clock.now)
            assert pose["left_arm"] == pose["right_arm"] == 90
            assert abs(pose["head"] - config.servos["head"].neutral) <= 4
            assert not done


def test_talking_passes_audio_cues_to_persistent_eye_controller(monkeypatch):
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: 0.0)
    animation = Animation(RobotConfig(), object(), seed=7)
    timeline = SimpleNamespace(sample=lambda elapsed: (True, 0.7))
    monkeypatch.setattr("market_bot.animation.SpeechTimeline.from_wav", lambda path: timeline)
    animation.set_speech("cached.wav")
    controller = animation.eyes
    animation.set_mode("talking")
    samples = []
    monkeypatch.setattr(
        controller,
        "frame",
        lambda now, **kwargs: samples.append(kwargs) or None,
    )
    animation.frame(0.2)
    assert samples == [{"paused": True, "emphasis": 0.7}]
    animation.set_mode("settle")
    assert animation.eyes is controller
