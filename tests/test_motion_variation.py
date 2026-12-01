import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from market_bot.animation import Animation
from market_bot.config import RobotConfig
from market_bot.motion import IdleMotion, neutral
from market_bot.trajectory import MOTION_SPEED_SCALES, PoseLimiter, TravelProfile


def test_each_joint_uses_all_requested_speed_steps_and_keeps_existing_acceleration():
    config = RobotConfig()
    limiter = PoseLimiter(config, speed_choices=MOTION_SPEED_SCALES, rng=random.Random(3))
    observed = {name: set() for name in config.servos}
    for move in range(60):
        targets = {name: (45 if move % 2 else 135) for name in config.servos}
        for _ in range(60):
            previous, velocity = limiter.pose.copy(), limiter.velocity.copy()
            pose = limiter.step(targets, 0.02)
            for name, spec in config.servos.items():
                scale = limiter.speed_scales[name]
                observed[name].add(scale)
                assert abs(pose[name] - previous[name]) <= spec.max_speed * scale * 0.02 + 1e-7
                assert (
                    abs(limiter.velocity[name] - velocity[name])
                    <= spec.max_acceleration * 0.02 + 1e-7
                )
                assert spec.min_angle <= pose[name] <= spec.max_angle
        assert limiter.at_rest(targets)
    assert observed == {name: set(values) for name, values in MOTION_SPEED_SCALES.items()}
    for name, choices in MOTION_SPEED_SCALES.items():
        for scale in choices:
            spec = config.servos[name]
            profile = TravelProfile(45, 135, spec, speed_scale=scale)
            assert profile.speed == pytest.approx(spec.max_speed * scale)
    assert config.servos["head"].max_speed == 400
    assert config.servos["left_arm"].max_speed == 150


def test_speed_draw_happens_once_per_move_and_direct_idle_head_never_draws():
    draws = []

    class Random:
        def choice(self, values):
            draws.append(values)
            return values[-1]

    config = RobotConfig()
    limiter = PoseLimiter(config, speed_choices=MOTION_SPEED_SCALES, rng=Random())
    targets = dict.fromkeys(config.servos, 120)
    for _ in range(100):
        limiter.step(targets, 0.02, direct_joints=("head",))
    assert draws == [MOTION_SPEED_SCALES["left_arm"], MOTION_SPEED_SCALES["right_arm"]]
    assert limiter.pose == targets
    assert limiter.profiles["head"] is None
    for _ in range(100):
        limiter.step(neutral(config), 0.02, direct_joints=("head",))
    assert len(draws) == 4


@pytest.mark.parametrize("head_speed", [20, 400])
def test_randomized_speech_motion_finishes_before_phrase_pauses(monkeypatch, head_speed):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    base = RobotConfig()
    config = replace(
        base, servos=dict(base.servos, head=replace(base.servos["head"], max_speed=head_speed))
    )
    animation = Animation(config, object(), seed=4)
    timeline = SimpleNamespace(phrases=((0, 10), (12, 18)))
    animation.set_mode("talking", timeline=timeline)
    for frame in range(1, 1001):
        clock.now = frame / 50
        pose, _, _ = animation.frame(clock.now)
        if 10 <= clock.now < 12 or clock.now >= 18:
            assert pose == neutral(config)


@pytest.mark.parametrize("seed", [0, 3])
def test_half_idle_frequency_doubles_event_timing_without_scaling_targets(monkeypatch, seed):
    reference = IdleMotion(RobotConfig(), random.Random(seed))
    slower = IdleMotion(RobotConfig(), random.Random(seed))
    for frame in range(1501):
        elapsed = frame / 25
        monkeypatch.setattr("market_bot.motion.IDLE_ACTIVITY_SCALE", 1)
        expected, _ = reference.frame(elapsed)
        monkeypatch.setattr("market_bot.motion.IDLE_ACTIVITY_SCALE", 0.5)
        actual, _ = slower.frame(elapsed * 2)
        assert actual == expected
        assert slower.gesture_count == reference.gesture_count


@pytest.mark.parametrize("narrow_limits", [False, True])
@pytest.mark.parametrize("talk_amplitude", [8, 45])
def test_idle_arms_mix_one_way_and_returning_gestures_with_varied_distances(
    narrow_limits, talk_amplitude
):
    base = RobotConfig()
    config = replace(
        base,
        servos={
            name: replace(
                spec,
                min_angle=85 if narrow_limits else spec.min_angle,
                max_angle=125 if narrow_limits else spec.max_angle,
                talk_amplitude=talk_amplitude,
            )
            if name != "head"
            else spec
            for name, spec in base.servos.items()
        },
    )
    motion = IdleMotion(config, random.Random(9))
    kinds, distances = set(), set()
    for _ in range(40):
        motion.frame(motion.next_at * 2 + 0.0001)
        gesture = motion.active
        kinds.add(gesture.return_to_start)
        for name, target in gesture.targets.items():
            distances.add(round(abs(target - gesture.origins[name]), 1))
            assert config.servos[name].min_angle <= target <= config.servos[name].max_angle
            offset = abs(target - config.servos[name].neutral)
            assert offset <= 40
            if not narrow_limits:
                assert offset >= 15
        # A one-way gesture stays at its new target even past the point where
        # a returning gesture begins its return trip.
        pose, _ = motion.frame((gesture.return_at + gesture.end))
        expected = gesture.origins if gesture.return_to_start else gesture.targets
        assert all(pose[name] == target for name, target in expected.items())
        pose, _ = motion.frame(gesture.end * 2 + 0.0001)
        assert motion.active is None
        assert all(pose[name] == target for name, target in expected.items())
    assert kinds == {False, True}
    assert len(distances) > 10


def test_idle_entry_keeps_existing_arm_positions_until_their_next_gesture():
    config = RobotConfig()
    initial = {"head": 105, "left_arm": 103, "right_arm": 78}
    motion = IdleMotion(config, random.Random(5), initial)
    assert motion.frame(0)[0] == initial
