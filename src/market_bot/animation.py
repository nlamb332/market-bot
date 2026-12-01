"""One hardware worker serializes movement and bounded eye transfers."""

import logging
import random
import threading
import time

from .eyes import EyeController
from .motion import (
    IdleMotion,
    ListeningMotion,
    TalkingMotion,
    neutral,
    startup_eye,
    startup_pose,
    wake_pose,
)
from .speech_cues import SpeechTimeline
from .trajectory import MOTION_SPEED_SCALES, PoseLimiter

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
        self.limiter = PoseLimiter(
            config, speed_choices=MOTION_SPEED_SCALES, rng=random.Random(seed)
        )
        self.last_frame = self.started
        self.talking = None
        self.listening = None
        self.idle = IdleMotion(config, self.rng, self.last_pose)
        # Facial timing survives conversational state changes and uses its own RNG.
        self.eyes = EyeController(random.Random(seed))
        self.speech_timeline = None
        self._generation = 0
        self._completed_generation = None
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

    def set_mode(self, mode, *, timeline=None, started=None):
        self.check()
        if mode not in ("idle", "startup", "wake", "listening", "thinking", "talking", "settle"):
            raise ValueError("Unknown animation mode")
        with self.lock:
            self._generation += 1
            self._completed_generation = None
            self.mode = mode
            self.started = time.monotonic() if started is None else started
            self.eyes.set_mode(mode, self.started)
            self.from_pose = self.last_pose.copy()
            self.talking = (
                TalkingMotion(self.config, self.rng, timeline, self.from_pose)
                if mode == "talking"
                else None
            )
            self.listening = (
                ListeningMotion(self.config, self.rng, self.from_pose)
                if mode == "listening"
                else None
            )
            self.idle = (
                IdleMotion(self.config, self.rng, self.from_pose) if mode == "idle" else None
            )
            if mode != "talking":
                self.speech_timeline = None
            self.done.clear()
        LOG.info("Animation: %s", mode)

    def start_talking(self, timeline, started):
        """Start motor and eye cue clocks at playback launch."""
        self.set_mode("talking", timeline=timeline, started=started)

    def set_speech(self, prepared):
        """Analyze cached playback off the hardware thread; no microphone data is used."""
        self.check()
        timeline = SpeechTimeline.from_wav(prepared)
        with self.lock:
            self.speech_timeline = timeline

    def wait(self, cancelled):
        while not cancelled.is_set():
            self.check()
            if self.done.wait(0.05):
                self.check()
                return True
        return False

    def frame(self, now, *, advance_servos=True):
        with self.lock:
            elapsed = max(0, now - self.started)
            paused, emphasis = False, 0.0
            if self.mode == "talking" and self.speech_timeline is not None:
                paused, emphasis = self.speech_timeline.sample(elapsed)
            eye = self.eyes.frame(now, paused=paused, emphasis=emphasis)
            if self.mode == "startup":
                pose, eye, finished = (
                    startup_pose(self.config, elapsed),
                    startup_eye(elapsed),
                    elapsed >= 10,
                )
            elif self.mode == "wake":
                pose, finished = wake_pose(self.config, elapsed), elapsed >= 1.2
            elif self.mode == "talking":
                pose, _ = self.talking.frame(elapsed)
                finished = False
            elif self.mode == "listening":
                pose, _ = self.listening.frame(elapsed)
                finished = False
            elif self.mode == "idle":
                pose, _ = self.idle.frame(elapsed)
                finished = False
            elif self.mode == "settle":
                pose = neutral(self.config)
                finished = elapsed >= 0.45
            else:
                pose, finished = neutral(self.config), False
            if advance_servos:
                self.last_pose = self.limiter.step(
                    pose,
                    max(0.0, now - self.last_frame),
                    direct_joints=("head",) if self.mode == "idle" else (),
                )
                self.last_frame = max(now, self.last_frame)
            finished = finished and advance_servos and self.limiter.at_rest(neutral(self.config))
            if finished:
                self._completed_generation = self._generation
                self.mode = "idle"
                self.started = now
                self.idle = IdleMotion(self.config, self.rng, self.last_pose)
                self.eyes.set_mode("idle", now)
            return self.last_pose.copy(), eye, finished

    def _worker(self):
        try:
            self.hardware.open()
            self.ready.set()
            next_servo = next_eye = time.monotonic()
            while not self.stop.is_set():
                now = time.monotonic()
                servo_due, eye_due = now >= next_servo, now >= next_eye
                if servo_due or eye_due:
                    pose, eye, finished = self.frame(now, advance_servos=servo_due)
                    if servo_due or finished:
                        self.hardware.servos(pose)
                    if servo_due:
                        next_servo += max(1, int((now - next_servo) / 0.02) + 1) * 0.02
                    if eye_due or finished:
                        self.hardware.eyes(eye)
                    if eye_due:
                        next_eye += max(1, int((now - next_eye) / 0.05) + 1) * 0.05
                    if finished:
                        with self.lock:
                            if self._completed_generation == self._generation:
                                self.done.set()
                # 32-byte OLED chunks take about 3 ms at a 100 kHz bus.
                # Re-check time between chunks rather than blocking on a full frame.
                if next_servo - time.monotonic() > 0.004 and self.hardware.pump():
                    continue
                self.stop.wait(min(0.005, max(0, min(next_servo, next_eye) - time.monotonic())))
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
