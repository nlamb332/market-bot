"""Time-based expressive eye motion, independent of servo choreography."""

import math
import random

from market_bot.motion import Eye, ease

_MODES = {"idle", "wake", "listening", "thinking", "talking", "settle", "startup"}


class EyeController:
    """Persistent eye expression and gaze controller driven by monotonic time."""

    def __init__(self, rng=None):
        self.rng = rng if rng is not None else random.Random()
        if isinstance(self.rng, (int, float)):
            self.rng = random.Random(self.rng)
        self.mode = "idle"
        self._last_now = None
        self._initialized = False
        self._tracks = {}
        self._next_gaze = 0.0
        self._return_at = None
        self._next_blink = 0.0
        self._blink_start = None
        self._blink_duration = 0.0

    def _now(self, now):
        now = float(now)
        if not math.isfinite(now):
            raise ValueError("now must be a finite monotonic timestamp")
        if self._last_now is not None:
            now = max(now, self._last_now)
        self._last_now = now
        return now

    def _initialize(self, now):
        initial = dict(
            zip(
                ("opening", "gaze", "gaze_y", "width", "upper_lid", "lower_lid"),
                self._posture("idle"),
                strict=True,
            )
        )
        for key, value in initial.items():
            self._tracks[key] = [value, value, now, 0.0]
        self._tracks["emphasis"] = [0.0, 0.0, now, 0.0]
        self._initialized = True
        self.mode = "idle"
        self._next_gaze = now + self.rng.uniform(1.2, 2.5)
        self._next_blink = now + self.rng.uniform(1.5, 3.5)

    @staticmethod
    def _posture(mode):
        # opening, x/y gaze, width, and curved upper/lower lid coverage
        return {
            "idle": (0.92, 0.0, 0.0, 1.0, 0.10, 0.02),
            "wake": (1.0, 0.0, 0.0, 1.12, 0.0, 0.0),
            "listening": (1.0, 0.0, 0.0, 1.0, 0.02, 0.0),
            "thinking": (0.88, 0.15, -0.35, 0.96, 0.14, 0.03),
            "talking": (0.96, 0.0, 0.0, 1.0, 0.06, 0.0),
            "settle": (0.96, 0.0, 0.0, 1.0, 0.04, 0.0),
            "startup": (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        }[mode]

    def _value(self, key, now):
        origin, target, started, duration = self._tracks[key]
        if duration <= 0:
            return target
        fraction = ease((now - started) / duration)
        return origin + (target - origin) * fraction

    def _values(self, now):
        return {key: self._value(key, now) for key in self._tracks}

    def _retarget(self, now, values, targets, duration):
        for key, target in targets.items():
            self._tracks[key] = [values[key], target, now, duration]

    def _gaze_interval(self):
        if self.mode == "listening":
            return self.rng.uniform(3.8, 6.5)
        if self.mode == "thinking":
            return self.rng.uniform(2.0, 3.8)
        return self.rng.uniform(1.8, 4.0)

    def _choose_gaze(self, now, values, paused=False):
        mode = self.mode
        if mode == "listening":
            # Listening remains centered, with occasional small refocusing.
            x, y = self.rng.uniform(-0.14, 0.14), self.rng.uniform(-0.10, 0.10)
        elif mode == "thinking":
            if self.rng.random() < 0.72:
                x = self.rng.choice((-1, 1)) * self.rng.uniform(0.24, 0.58)
                y = -self.rng.uniform(0.24, 0.62)
            else:
                x, y = self.rng.uniform(-0.12, 0.12), self.rng.uniform(-0.10, 0.10)
        elif mode in ("idle", "talking"):
            if self.rng.random() < 0.42:
                x = self.rng.choice((-1, 1)) * self.rng.uniform(0.34, 0.78)
                y = self.rng.uniform(-0.18, 0.18)
            else:
                x, y = self.rng.uniform(-0.12, 0.12), self.rng.uniform(-0.10, 0.10)
        else:
            x, y = 0.0, 0.0
        if paused:
            x *= 0.45
            y *= 0.45
        duration = self.rng.uniform(0.28, 0.65)
        self._retarget(now, values, {"gaze": x, "gaze_y": y}, duration)
        if mode in ("idle", "talking") and (abs(x) > 0.25 or abs(y) > 0.25):
            hold = self.rng.uniform(0.45, 1.2)
            self._return_at = now + duration + hold
            self._next_gaze = self._return_at + self._gaze_interval()
        else:
            self._return_at = None
            hold = self.rng.uniform(0.45, 1.2) if abs(x) > 0.25 or abs(y) > 0.25 else 0.0
            self._next_gaze = now + duration + hold + self._gaze_interval()

    def _blink_interval(self):
        if self.mode == "listening":
            return self.rng.uniform(3.0, 5.8)
        if self.mode == "thinking":
            return self.rng.uniform(2.6, 5.0)
        return self.rng.uniform(2.1, 4.8)

    def set_mode(self, mode, now):
        if mode not in _MODES:
            raise ValueError(f"unknown eye mode: {mode!r}")
        now = self._now(now)
        if not self._initialized:
            self._initialize(now)
        values = self._values(now)
        self.mode = mode
        targets = dict(
            zip(
                ("opening", "gaze", "gaze_y", "width", "upper_lid", "lower_lid"),
                self._posture(mode),
                strict=True,
            )
        )
        if mode == "settle":
            targets["gaze"] = 0.0
            targets["gaze_y"] = 0.0
        duration = 0.38 if mode == "wake" else 0.55 if mode == "settle" else 0.42
        self._retarget(now, values, targets, duration)
        self._return_at = None
        self._next_gaze = now + self._gaze_interval()
        # Blinks are deliberately not reset here: mode changes cannot cancel one.

    def frame(self, now, *, emphasis=0.0, paused=False):
        now = self._now(now)
        if not self._initialized:
            self._initialize(now)
        values = self._values(now)
        if self._return_at is not None and now >= self._return_at:
            self._retarget(
                now,
                values,
                {"gaze": 0.0, "gaze_y": 0.0},
                self.rng.uniform(0.28, 0.45),
            )
            self._return_at = None
            values = self._values(now)
        if now >= self._next_gaze:
            self._choose_gaze(now, values, paused=paused)
            values = self._values(now)
        if now >= self._next_blink:
            self._blink_start = self._next_blink
            self._blink_duration = self.rng.uniform(0.25, 0.39)
            self._next_blink = self._blink_start + self._blink_duration + self._blink_interval()

        blink = 1.0
        if self._blink_start is not None:
            elapsed = now - self._blink_start
            if 0 <= elapsed <= self._blink_duration:
                phase = elapsed / self._blink_duration
                if phase < 0.31:
                    blink = 1 - ease(phase / 0.31)
                elif phase < 0.59:
                    blink = 0.0
                else:
                    blink = ease((phase - 0.59) / 0.41)

        emphasis = float(emphasis)
        if not math.isfinite(emphasis):
            emphasis = 0.0
        emphasis = max(0.0, min(1.0, emphasis))
        current_emphasis = self._value("emphasis", now)
        if abs(emphasis - self._tracks["emphasis"][1]) > 0.01:
            self._tracks["emphasis"] = [current_emphasis, emphasis, now, 0.22]
            current_emphasis = self._value("emphasis", now)
        opening = min(1.0, values["opening"] + 0.05 * current_emphasis) * blink
        width = values["width"] + 0.03 * current_emphasis
        return Eye(
            opening=max(0.0, min(1.0, opening)),
            gaze=max(-1.0, min(1.0, values["gaze"])),
            gaze_y=max(-1.0, min(1.0, values["gaze_y"])),
            width=max(0.5, min(1.5, width)),
            upper_lid=max(0.0, min(1.0, values["upper_lid"])),
            lower_lid=max(0.0, min(1.0, values["lower_lid"])),
        )
