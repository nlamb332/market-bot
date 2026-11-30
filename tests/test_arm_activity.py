import random
from types import SimpleNamespace

import pytest

from market_bot.animation import Animation
from market_bot.config import RobotConfig
from market_bot.motion import IdleMotion, TalkingMotion, neutral
from market_bot.trajectory import PoseLimiter


def idle_gesture_count(config, seed, start=0, seconds=60):
    motion = IdleMotion(config, random.Random(seed))
    count = 0
    previous = None
    for frame in range(int(start * 50), int((start + seconds) * 50)):
        pose, _ = motion.frame(frame / 50)
        assert pose["head"] == config.servos["head"].neutral
        assert 45 <= pose["left_arm"] <= 135
        assert 45 <= pose["right_arm"] <= 135
        if motion.active is not None and motion.active is not previous:
            count += 1
        previous = motion.active
    return count


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_talking_has_much_more_arm_activity_than_idle_and_fills_long_phrases(seed):
    config = RobotConfig()
    idle_count = idle_gesture_count(config, seed)
    timeline = SimpleNamespace(phrases=((0, 60),))
    motion = TalkingMotion(config, random.Random(seed), timeline)
    arm_events = [(start, end, kind) for start, end, kind in motion.events if kind != "head"]
    assert 8 <= idle_count <= 20
    assert len(arm_events) >= 3 * idle_count
    assert len(arm_events) >= 35
    assert max(start for start, _, _ in arm_events) > 55
    for frame in range(3000):
        pose, _ = motion.frame(frame / 50)
        for name in ("left_arm", "right_arm"):
            assert 45 <= pose[name] <= 135


def test_idle_gestures_continue_after_an_hour():
    assert idle_gesture_count(RobotConfig(), seed=3, start=3600) >= 8


def test_talking_returns_actual_motor_outputs_to_neutral_during_phrase_pauses():
    config = RobotConfig()
    timeline = SimpleNamespace(phrases=((0, 8), (10, 16)))
    motion = TalkingMotion(config, random.Random(7), timeline)
    limiter = PoseLimiter(config)
    for start, end, _ in motion.events:
        assert any(
            phrase_start <= start < end <= phrase_end
            for phrase_start, phrase_end in timeline.phrases
        )
    previous = neutral(config)
    for frame in range(1001):
        elapsed = frame / 50
        goal, _ = motion.frame(elapsed)
        pose = limiter.step(goal, 0.02)
        for name, spec in config.servos.items():
            assert abs(pose[name] - previous[name]) <= spec.max_speed * 0.02 + 1e-7
        if 8 <= elapsed < 10 or elapsed >= 16:
            assert pose == neutral(config)
        previous = pose


def test_main_idle_moves_both_arms_at_bounded_speed_and_listening_remains_quiet(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    config = RobotConfig()
    animation = Animation(config, object(), seed=0)
    animation.set_mode("idle")
    moved = set()
    previous = neutral(config)
    for frame in range(1, 3001):
        clock.now = frame / 50
        pose, _, done = animation.frame(clock.now)
        assert not done
        for name in ("left_arm", "right_arm"):
            assert 45 <= pose[name] <= 135
            assert abs(pose[name] - previous[name]) <= 150 * 0.02 + 1e-7
            if pose[name] != config.servos[name].neutral:
                moved.add(name)
        previous = pose
    assert moved == {"left_arm", "right_arm"}
    animation.set_mode("listening")
    for frame in range(1, 151):
        clock.now = 60 + frame / 50
        pose, _, _ = animation.frame(clock.now)
    assert pose["left_arm"] == pose["right_arm"] == 90


def test_startup_completion_initializes_recurring_idle_motion(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    animation = Animation(RobotConfig(), object(), seed=4)
    animation.set_mode("startup")
    done = False
    idle_moved = False
    for frame in range(1, 1001):
        clock.now = frame / 50
        pose, _, completed = animation.frame(clock.now)
        done = done or completed
        if done and any(pose[name] != 90 for name in ("left_arm", "right_arm")):
            idle_moved = True
    assert done and idle_moved
