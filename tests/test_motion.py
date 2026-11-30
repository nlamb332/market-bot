import random
from dataclasses import replace

import pytest

from market_bot.config import RobotConfig, ServoConfig
from market_bot.motion import (
    Eye,
    ListeningMotion,
    TalkingMotion,
    ease,
    neutral,
    render_eye,
    startup_eye,
    startup_pose,
    wake_pose,
)
from market_bot.trajectory import PoseLimiter


def test_startup_is_two_parallel_windows_and_neutral_at_boundaries():
    config = RobotConfig()
    rest = neutral(config)
    for boundary in (0, 5, 10, 11):
        assert startup_pose(config, boundary) == rest
    first = startup_pose(config, 1)
    second = startup_pose(config, 6)
    assert first["head"] != 90
    assert first["left_arm"] == first["right_arm"] == 90
    assert second["head"] == 90
    assert second["left_arm"] == second["right_arm"] != 90
    # Eyes blink in both windows while the relevant servos are moving.
    assert startup_eye(1.25 + 0.18).opening == 0
    assert startup_eye(6.3 + 0.18).opening == 0
    assert startup_eye(10).opening == 1


def test_wake_pose_reaches_both_arms_at_120_and_returns():
    config = RobotConfig()
    assert wake_pose(config, 0.05)["left_arm"] > 90
    assert wake_pose(config, 0.05)["right_arm"] == 90
    assert wake_pose(config, 0.55)["left_arm"] == wake_pose(config, 0.55)["right_arm"] == 120
    assert wake_pose(config, 1.2) == neutral(config)


def test_talking_varies_all_joints_and_eyes_within_configured_limits():
    config = RobotConfig()
    timeline = type(
        "SpeechTimeline",
        (),
        {"duration": 12.0, "phrases": tuple((i * 2, i * 2 + 1.8) for i in range(6))},
    )()
    motion = TalkingMotion(config, random.Random(20), timeline=timeline)
    poses, openings = [], []
    for frame in range(400):
        pose, eye = motion.frame(frame / 50)
        poses.append(pose)
        openings.append(eye.opening)
        for name, value in pose.items():
            spec = config.servos[name]
            assert spec.min_angle <= value <= spec.max_angle
            assert abs(value - spec.neutral) <= spec.talk_amplitude + 1e-8
    assert min(openings) == 0
    assert max(openings) == 1
    assert any(
        max(p[name] for p in poses) - min(p[name] for p in poses) > 0 for name in config.servos
    )
    # Choreography requests held poses; only the planner's bounded output goes
    # to the hardware, so a new goal cannot create a full-angle output jump.
    limiter = PoseLimiter(config)
    previous = neutral(config)
    for goal in poses:
        actual = limiter.step(goal, 0.02)
        for name, spec in config.servos.items():
            assert abs(actual[name] - previous[name]) <= spec.max_speed * 0.02 + 1e-8
        previous = actual
    # Seeded variety emerges over a set of conversational timelines, with no forced cycle.
    moved = set()
    for seed in range(20):
        candidate = TalkingMotion(config, random.Random(seed), timeline=timeline)
        for t in (i / 50 for i in range(600)):
            pose, _ = candidate.frame(t)
            moved.update(
                name for name in config.servos if pose[name] != config.servos[name].neutral
            )
    assert moved == set(config.servos)


def test_talking_respects_phrase_pauses_and_silent_timeline():
    config = RobotConfig()
    silent = type("SpeechTimeline", (), {"duration": 3.0, "phrases": ()})()
    motion = TalkingMotion(config, random.Random(4), timeline=silent)
    assert all(motion.frame(t)[0] == neutral(config) for t in (0, 0.5, 1, 2.9, 9))
    timeline = type("SpeechTimeline", (), {"duration": 4.0, "phrases": ((1.0, 1.7),)})()
    motion = TalkingMotion(config, random.Random(4), timeline=timeline)
    rest = neutral(config)
    assert motion.frame(0.8)[0] == rest
    assert motion.frame(2.0)[0] == rest
    assert motion.frame(3.9)[0] == rest


def test_listening_keeps_arms_quiet_and_is_reproducible():
    config = RobotConfig()
    a = ListeningMotion(config, random.Random(3))
    b = ListeningMotion(config, random.Random(3))
    for t in (0, 1, 3, 3.3, 4, 10):
        pose, _ = a.frame(t)
        assert pose == b.frame(t)[0]
        assert pose["left_arm"] == pose["right_arm"] == 90
        assert abs(pose["head"] - 90) <= 4
    _, reached, release, _, _ = a.shifts[0]
    held = [a.frame(t)[0]["head"] for t in (reached + 0.1, (reached + release) / 2, release - 0.1)]
    assert len(set(held)) == 1
    shifted_start = {"head": 105, "left_arm": 115, "right_arm": 115}
    from_shift = ListeningMotion(config, random.Random(2), initial_pose=shifted_start)
    assert from_shift.frame(0)[0] == neutral(config)


def test_eye_raster_closing_and_gaze_need_no_font_file():
    opened, closed = render_eye(Eye()), render_eye(Eye(0))
    assert len(opened) == len(closed) == 512
    assert sum(b.bit_count() for b in opened) > sum(b.bit_count() for b in closed)
    assert render_eye(Eye(1, -1)) != render_eye(Eye(1, 1))


def test_pulse_mapping_inversion_and_soft_limits():
    normal = ServoConfig(0)
    inverted = replace(normal, inverted=True)
    assert normal.pulse_us(90) == inverted.pulse_us(90) == 1500
    assert normal.pulse_us(60) == inverted.pulse_us(120)
    assert normal.pulse_us(-100) == normal.pulse_us(normal.min_angle)
    with pytest.raises(ValueError):
        normal.pulse_us(float("nan"))


def test_short_ramp_profile_is_continuous_monotonic_and_endpoint_exact():
    assert ease(0) == 0 and ease(1) == 1
    values = [ease(i / 1000) for i in range(1001)]
    assert values == sorted(values)
    assert ease(0.5) == pytest.approx(0.5)
