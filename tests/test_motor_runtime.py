from types import SimpleNamespace

from market_bot.animation import Animation
from market_bot.config import RobotConfig
from market_bot.motion import neutral


def test_eye_only_frame_does_not_advance_the_commanded_motor_state(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    animation = Animation(RobotConfig(), object(), seed=3)
    animation.set_mode("wake")
    pose, _, _ = animation.frame(0.2)
    velocity = animation.limiter.velocity.copy()
    observed, _, done = animation.frame(0.21, advance_servos=False)
    assert observed == pose
    assert animation.limiter.velocity == velocity
    assert animation.last_frame == 0.2
    assert not done


def test_idle_worker_sends_visible_head_and_arm_motion_to_backend(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    samples = []

    class VirtualStop:
        def is_set(self):
            return clock.now >= 30

        def wait(self, duration):
            clock.now += max(duration, 0.000001)

    hardware = SimpleNamespace(
        open=lambda: None,
        close=lambda: None,
        servos=lambda pose: samples.append((clock.now, dict(pose))),
        eyes=lambda eye: None,
        pump=lambda: False,
    )
    config = RobotConfig()
    animation = Animation(config, hardware, seed=0)
    animation.stop = VirtualStop()
    animation.set_mode("idle")
    animation._worker()
    animation.check()
    for name, minimum in (("head", 6), ("left_arm", 15), ("right_arm", 15)):
        deviations = [(at, abs(pose[name] - config.servos[name].neutral)) for at, pose in samples]
        assert max(delta for _, delta in deviations) >= minimum
        assert any(at < 8 and delta >= minimum for at, delta in deviations)
        assert any(at > 15 and delta >= minimum for at, delta in deviations)


def test_actual_idle_head_steps_have_gentle_ramps_and_full_travel(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    animation = Animation(RobotConfig(), object(), seed=0)
    animation.set_mode("idle")
    previous_position, previous_velocity, last_direction = 90, 0, -1
    reached = set()
    for frame in range(1, 4001):
        clock.now = frame / 50
        pose, _, _ = animation.frame(clock.now)
        position = pose["head"]
        velocity = animation.limiter.velocity["head"]
        assert 45 <= position <= 135
        assert abs(position - previous_position) <= 90 * 0.02 + 1e-7
        assert abs(velocity) <= 90 + 1e-7
        assert abs(velocity - previous_velocity) <= 600 * 0.02 + 1e-7
        if abs(velocity) < 1e-7 and position in (45, 75, 105, 135):
            reached.add(position)
        if abs(velocity) > 1e-7:
            direction = 1 if velocity > 0 else -1
            if direction != last_direction:
                assert min(abs(previous_position - 45), abs(previous_position - 135)) < 0.1
            last_direction = direction
        previous_position, previous_velocity = position, velocity
    assert reached == {45, 75, 105, 135}


def test_main_startup_reaches_tested_cruise_rates_and_finishes_at_rest(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    config = RobotConfig()
    animation = Animation(config, object(), seed=3)
    animation.set_mode("startup")
    previous = neutral(config)
    peaks = dict.fromkeys(previous, 0.0)
    for frame in range(1, 551):
        clock.now = frame / 50
        pose, _, done = animation.frame(clock.now)
        for name, spec in config.servos.items():
            speed = abs(pose[name] - previous[name]) / 0.02
            peaks[name] = max(peaks[name], speed)
            assert speed <= spec.max_speed + 1e-7
            assert spec.min_angle <= pose[name] <= spec.max_angle
        previous = pose
        if done:
            break
    assert done and pose == neutral(config)
    assert peaks["head"] >= 399
    assert peaks["left_arm"] >= 149 and peaks["right_arm"] >= 149


def test_mode_change_during_travel_finishes_and_returns_without_resetting_pose(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    config = RobotConfig()
    animation = Animation(config, object(), seed=3)
    animation.set_mode("wake")
    previous, _, _ = animation.frame(0.02)
    clock.now = 0.02
    animation.set_mode("settle")
    for frame in range(2, 101):
        clock.now = frame / 50
        pose, _, done = animation.frame(clock.now)
        for name, spec in config.servos.items():
            assert abs(pose[name] - previous[name]) <= spec.max_speed * 0.02 + 1e-7
        previous = pose
        if done:
            break
    assert done and pose == neutral(config)


def test_completed_old_mode_does_not_signal_a_new_mode_waiter(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("market_bot.animation.time.monotonic", lambda: clock.now)
    observations = []
    switched = []

    class VirtualStop:
        def is_set(self):
            return clock.now >= 0.7

        def wait(self, duration):
            if switched:
                observations.append(animation.done.is_set())
            clock.now += max(duration, 0.000001)

    def write_pose(pose):
        # Simulate the caller selecting another mode after frame completion,
        # but before the worker has signalled that frame's completion event.
        if animation.mode == "idle" and not switched:
            switched.append(True)
            animation.set_mode("listening")

    hardware = SimpleNamespace(
        open=lambda: None,
        close=lambda: None,
        servos=write_pose,
        eyes=lambda eye: None,
        pump=lambda: False,
    )
    animation = Animation(RobotConfig(), hardware, seed=3)
    animation.stop = VirtualStop()
    animation.set_mode("settle")
    animation._worker()
    animation.check()
    assert switched and observations
    assert not any(observations)
