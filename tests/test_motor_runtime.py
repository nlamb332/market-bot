from types import SimpleNamespace

from market_bot.animation import Animation
from market_bot.config import RobotConfig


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
