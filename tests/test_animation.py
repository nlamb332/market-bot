import threading

import pytest

from market_bot.animation import Animation
from market_bot.config import RobotConfig
from market_bot.motion import neutral


def test_animation_modes_finish_at_exact_choreography_boundaries():
    config = RobotConfig()
    animation = Animation(config, object(), seed=3)
    animation.set_mode("startup")
    start = animation.started
    pose, _, done = animation.frame(start + 5)
    assert pose == neutral(config) and not done
    pose, eye, done = animation.frame(start + 10)
    assert pose == neutral(config) and eye.opening == 1 and done
    assert animation.mode == "idle"
    animation.set_mode("wake")
    pose, _, done = animation.frame(animation.started + 0.6)
    assert pose["left_arm"] == pose["right_arm"] == 120 and not done
    pose, _, done = animation.frame(animation.started + 1.3)
    assert pose == neutral(config) and done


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
