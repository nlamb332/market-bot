"""One hardware worker serializes movement and bounded eye transfers."""

import logging
import random
import threading
import time

from .motion import Eye, TalkingMotion, ease, neutral, startup_eye, startup_pose, wake_pose

LOG = logging.getLogger(__name__)


class Animation:
    def __init__(self, config, hardware, seed=None):
        self.config, self.hardware = config, hardware
        self.rng = random.Random(seed)
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.mode, self.started = "idle", time.monotonic()
        self.last_pose = neutral(config)
        self.from_pose = self.last_pose.copy()
        self.talking = None
        self.error = None
        self.thread = threading.Thread(target=self._worker, name="market-bot-hardware", daemon=True)

    def start(self):
        self.thread.start()
        if not self.ready.wait(15):
            raise RuntimeError("Hardware initialization timed out")
        self.check()

    def check(self):
        if self.error is not None:
            raise RuntimeError("Animation/hardware worker failed") from self.error

    def set_mode(self, mode):
        self.check()
        if mode not in ("idle", "startup", "wake", "talking", "settle"):
            raise ValueError("Unknown animation mode")
        with self.lock:
            self.mode, self.started = mode, time.monotonic()
            self.from_pose = self.last_pose.copy()
            self.talking = TalkingMotion(self.config, self.rng) if mode == "talking" else None
            self.done.clear()
        LOG.info("Animation: %s", mode)

    def wait(self, cancelled):
        while not cancelled.is_set():
            self.check()
            if self.done.wait(0.05):
                self.check()
                return True
        return False

    def frame(self, now):
        with self.lock:
            elapsed = max(0, now - self.started)
            if self.mode == "startup":
                pose, eye, finished = (
                    startup_pose(self.config, elapsed),
                    startup_eye(elapsed),
                    elapsed >= 10,
                )
            elif self.mode == "wake":
                pose, eye, finished = wake_pose(self.config, elapsed), Eye(), elapsed >= 1.2
            elif self.mode == "talking":
                pose, eye = self.talking.frame(elapsed)
                finished = False
            elif self.mode == "settle":
                u = ease(elapsed / 0.45)
                pose = {
                    name: self.from_pose[name] + (target - self.from_pose[name]) * u
                    for name, target in neutral(self.config).items()
                }
                eye, finished = Eye(), elapsed >= 0.45
            else:
                pose, eye, finished = neutral(self.config), Eye(), False
            self.last_pose = pose
            if finished:
                self.mode = "idle"
            return pose, eye, finished

    def _worker(self):
        try:
            self.hardware.open()
            self.ready.set()
            next_servo, next_eye = time.monotonic(), 0.0
            while not self.stop.is_set():
                now = time.monotonic()
                if now >= next_servo:
                    pose, eye, finished = self.frame(now)
                    self.hardware.servos(pose)
                    if now >= next_eye or finished:
                        self.hardware.eyes(eye)
                        next_eye = now + 1 / 12
                    if finished:
                        self.done.set()
                    next_servo += max(1, int((now - next_servo) / 0.02) + 1) * 0.02
                # 32-byte OLED chunks take about 3 ms at a 100 kHz bus.
                # Re-check time between chunks rather than blocking on a full frame.
                if next_servo - time.monotonic() > 0.004 and self.hardware.pump():
                    continue
                self.stop.wait(min(0.005, max(0, next_servo - time.monotonic())))
        except BaseException as error:
            self.error = error
            self.ready.set()
            LOG.exception("Hardware worker stopped")
        finally:
            try:
                self.hardware.close()
            except Exception as error:
                self.error = self.error or error
                LOG.exception("Hardware cleanup failed")
            self.done.set()

    def close(self):
        self.stop.set()
        if self.thread.ident is not None:
            self.thread.join(5)
            if self.thread.is_alive():
                LOG.error("Hardware worker has not exited; do not start a second controller")
