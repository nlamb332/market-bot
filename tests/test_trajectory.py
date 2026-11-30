from dataclasses import replace

import pytest

from market_bot.config import RobotConfig
from market_bot.motion import neutral
from market_bot.trajectory import PoseLimiter, TravelProfile


def test_speed_acceleration_and_continuity_through_abrupt_target_changes():
    config = RobotConfig()
    limiter = PoseLimiter(config)
    previous = neutral(config)
    previous_velocity = {name: 0.0 for name in previous}
    for frame in range(600):
        offset = (20, -20, 0)[(frame // 100) % 3]
        targets = {name: spec.neutral + offset for name, spec in config.servos.items()}
        current = limiter.step(targets, 0.02)
        for name, spec in config.servos.items():
            velocity = (current[name] - previous[name]) / 0.02
            acceleration = (velocity - previous_velocity[name]) / 0.02
            assert abs(velocity) <= spec.max_speed + 1e-8
            assert abs(acceleration) <= spec.max_acceleration + 1e-6
            assert spec.min_angle <= current[name] <= spec.max_angle
            previous_velocity[name] = velocity
        previous = current
    for _ in range(100):
        limiter.step(neutral(config), 0.02)
    assert limiter.at_rest(neutral(config))


def test_per_joint_configuration_and_soft_limits_are_obeyed():
    base = RobotConfig()
    config = replace(
        base,
        servos={
            name: replace(spec, max_speed=20 + spec.channel * 10, min_angle=85, max_angle=125)
            for name, spec in base.servos.items()
        },
    )
    limiter = PoseLimiter(config)
    previous = neutral(config)
    for frame in range(500):
        targets = {name: -100 if frame < 250 else 200 for name in config.servos}
        pose = limiter.step(targets, 0.02)
        for name, spec in config.servos.items():
            assert spec.min_angle <= pose[name] <= spec.max_angle
            assert abs(pose[name] - previous[name]) <= spec.max_speed * 0.02 + 1e-8
        previous = pose


def test_worker_stall_does_not_create_large_catchup_jump():
    config = RobotConfig()
    limiter = PoseLimiter(config)
    target = {name: spec.max_angle for name, spec in config.servos.items()}
    pose = limiter.step(target, 10)
    assert max(abs(pose[name] - spec.neutral) for name, spec in config.servos.items()) <= 4
    assert limiter.step(target, 0) == pose
    with pytest.raises(ValueError):
        limiter.step(target, float("nan"))


@pytest.mark.parametrize("name", ["head", "left_arm", "right_arm"])
@pytest.mark.parametrize("target", [60, 90.1, 120])
def test_travel_profiles_finish_exactly_with_bounded_speed_and_acceleration(name, target):
    spec = RobotConfig().servos[name]
    profile = TravelProfile(spec.neutral, target, spec)
    previous_position, previous_velocity = profile.sample(0)
    dt = 0.0001
    elapsed = dt
    while elapsed <= profile.duration + dt:
        position, velocity = profile.sample(elapsed)
        assert min(spec.neutral, target) <= position <= max(spec.neutral, target)
        assert abs(velocity) <= spec.max_speed + 1e-7
        assert abs(velocity - previous_velocity) <= spec.max_acceleration * dt + 1e-6
        assert abs(position - previous_position) <= spec.max_speed * dt + 1e-7
        previous_position, previous_velocity = position, velocity
        elapsed += dt
    assert profile.sample(profile.duration + 1) == (target, 0)


def test_in_flight_profile_cannot_be_mistaken_for_rest_near_its_start():
    base = RobotConfig()
    config = replace(
        base, servos={name: replace(spec, max_acceleration=1) for name, spec in base.servos.items()}
    )
    limiter = PoseLimiter(config)
    limiter.step({name: 100 for name in config.servos}, 0.02)
    assert not limiter.at_rest(neutral(config))
