import random
from dataclasses import replace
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
        assert 45 <= pose["head"] <= 135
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
    assert 4 <= idle_count <= 10
    assert len(arm_events) >= 3 * idle_count
    assert len(arm_events) >= 35
    assert max(start for start, _, _ in arm_events) > 55
    for frame in range(3000):
        pose, _ = motion.frame(frame / 50)
        for name in ("left_arm", "right_arm"):
            assert 45 <= pose[name] <= 135


def test_idle_gestures_continue_after_an_hour():
    assert idle_gesture_count(RobotConfig(), seed=3, start=3600) >= 4


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_idle_head_holds_30_degree_steps_and_reverses_only_at_limits(seed):
    motion = IdleMotion(RobotConfig(), random.Random(seed))
    changes = []
    previous = 90
    for frame in range(4001):
        pose, _ = motion.frame(frame / 50)
        if pose["head"] != previous:
            changes.append(pose["head"])
            previous = pose["head"]
    assert changes[:8] == [75, 45, 75, 105, 135, 105, 75, 45]
    assert set(changes) == {45, 75, 105, 135}
    assert all(abs(b - a) == 30 for a, b in zip(changes, changes[1:], strict=False))


def test_idle_entry_holds_current_head_pose_and_respects_narrower_limits():
    config = RobotConfig()
    config = replace(
        config,
        servos=dict(
            config.servos, head=replace(config.servos["head"], min_angle=70, max_angle=125)
        ),
    )
    motion = IdleMotion(config, random.Random(0), initial_pose={"head": 115})
    assert motion.frame(0)[0]["head"] == 115
    positions = {motion.frame(frame / 50)[0]["head"] for frame in range(3001)}
    assert min(positions) == 70 and max(positions) == 125
    assert all(70 <= position <= 125 for position in positions)


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("amplitude", [45, 60])
def test_actual_talking_outputs_reach_both_endpoints_frequently(seed, amplitude):
    config = RobotConfig()
    config = replace(
        config,
        servos={
            name: replace(
                spec, min_angle=90 - amplitude, max_angle=90 + amplitude, talk_amplitude=amplitude
            )
            if name in ("left_arm", "right_arm")
            else spec
            for name, spec in config.servos.items()
        },
    )
    motion = TalkingMotion(config, random.Random(seed), SimpleNamespace(phrases=((0, 20),)))
    limiter = PoseLimiter(config)
    hits = {name: [] for name in ("left_arm", "right_arm")}
    last_endpoint = dict.fromkeys(hits)
    for frame in range(1001):
        elapsed = frame / 50
        goal, _ = motion.frame(elapsed)
        actual = limiter.step(goal, 0.02)
        for name in hits:
            spec = config.servos[name]
            for endpoint in (spec.min_angle, spec.max_angle):
                if abs(actual[name] - endpoint) < 0.1 and endpoint != last_endpoint[name]:
                    hits[name].append((elapsed, endpoint))
                    last_endpoint[name] = endpoint
    for visits in hits.values():
        assert len(visits) >= (14 if amplitude == 45 else 12)
        assert {endpoint for _, endpoint in visits} == {90 - amplitude, 90 + amplitude}
        assert max(b[0] - a[0] for a, b in zip(visits, visits[1:], strict=False)) < (
            2.1 if amplitude == 45 else 2.5
        )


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


def test_main_idle_moves_all_joints_and_listening_remains_quiet(monkeypatch):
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
        for name, spec in config.servos.items():
            assert spec.min_angle <= pose[name] <= spec.max_angle
            if name != "head":
                assert abs(pose[name] - previous[name]) <= spec.max_speed * 2 * 0.02 + 1e-7
            if pose[name] != config.servos[name].neutral:
                moved.add(name)
        previous = pose
    assert moved == set(config.servos)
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
