import random
from dataclasses import replace

import pytest

from market_bot.config import RobotConfig, ServoConfig
from market_bot.motion import (
    Eye,
    TalkingMotion,
    ease,
    neutral,
    render_eye,
    startup_eye,
    startup_pose,
    wake_pose,
)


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
    for t in (0.4, 0.6, 0.8):
        pose = wake_pose(config, t)
        assert pose == {"head": 90, "left_arm": 120, "right_arm": 120}
    assert wake_pose(config, 1.2) == neutral(config)


def test_talking_varies_all_joints_and_eyes_within_configured_limits():
    config = RobotConfig()
    motion = TalkingMotion(config, random.Random(20))
    poses, openings = [], []
    for frame in range(1500):
        pose, eye = motion.frame(frame / 50)
        poses.append(pose)
        openings.append(eye.opening)
        for name, value in pose.items():
            spec = config.servos[name]
            assert spec.min_angle <= value <= spec.max_angle
            assert abs(value - spec.neutral) <= spec.talk_amplitude + 1e-8
    assert min(openings) == 0
    assert max(openings) == 1
    for name in config.servos:
        assert max(p[name] for p in poses) - min(p[name] for p in poses) > 5
    # Changes remain bounded; targets are not randomly jumped on every frame.
    for a, b in zip(poses, poses[1:], strict=False):
        assert max(abs(a[name] - b[name]) for name in config.servos) < 3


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
