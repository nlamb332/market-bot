"""Pure choreography functions, independent of wall clocks and hardware."""

import math
import random
from dataclasses import dataclass


def ease(u):
    u = max(0.0, min(1.0, u))
    ramp = 0.12
    if u < ramp:
        return u * u / (2 * ramp * (1 - ramp))
    if u > 1 - ramp:
        return 1 - (1 - u) ** 2 / (2 * ramp * (1 - ramp))
    return (u - ramp / 2) / (1 - ramp)


def _minimum_jerk(u):
    """Quintic easing with zero velocity and acceleration at both ends."""
    u = max(0.0, min(1.0, u))
    return u**3 * (10 + u * (-15 + 6 * u))


def neutral(config):
    return {name: spec.neutral for name, spec in config.servos.items()}


def startup_pose(config, elapsed):
    """Exactly 10 seconds: head 0..5, both arms 5..10, neutral at boundaries."""
    pose = neutral(config)
    if 0 <= elapsed < 10:
        names = ("head",) if elapsed < 5 else ("left_arm", "right_arm")
        local = elapsed if elapsed < 5 else elapsed - 5
        # Two cycles with an envelope that begins/ends at rest.
        envelope = math.sin(math.pi * local / 5) ** 2
        offset = config.startup_amplitude * envelope * math.sin(4 * math.pi * local / 5)
        for name in names:
            pose[name] = config.servos[name].clamp(pose[name] + offset)
    return pose


def wake_pose(config, elapsed):
    pose = neutral(config)
    if elapsed < 0:
        return pose
    for name, delay in (("left_arm", 0.0), ("right_arm", 0.12)):
        local = elapsed - delay
        if local < 0:
            fraction = 0
        elif local < 0.35:
            fraction = ease(local / 0.35)
        elif local < 0.72:
            fraction = 1
        elif local < 1.08:
            fraction = 1 - ease((local - 0.72) / 0.36)
        else:
            fraction = 0
        pose[name] = config.servos[name].clamp(
            pose[name] + (config.wake_angle - pose[name]) * fraction
        )
    head = config.servos["head"]
    pose["head"] = head.clamp(
        head.neutral + min(2.0, head.talk_amplitude) * math.sin(math.pi * min(1, elapsed / 1.2))
    )
    return pose


@dataclass(frozen=True)
class Eye:
    opening: float = 1.0
    gaze: float = 0.0
    gaze_y: float = 0.0
    width: float = 1.0
    upper_lid: float = 0.0
    lower_lid: float = 0.0


def blink_opening(elapsed, start, duration=0.36):
    phase = (elapsed - start) / duration
    if not 0 <= phase <= 1:
        return 1.0
    if phase < 0.30:
        return 1 - ease(phase / 0.30)
    if phase < 0.65:
        return 0.0
    return ease((phase - 0.65) / 0.35)


def startup_eye(elapsed):
    for start in (0.25, 1.25, 2.5, 3.8, 5.0, 6.3, 7.5, 8.8):
        opening = blink_opening(elapsed, start)
        if opening < 1:
            return Eye(opening)
    return Eye()


class TalkingMotion:
    """Sparse gestures scheduled inside speech phrases, with stable rest between them."""

    def __init__(self, config, rng=None, timeline=None, initial_pose=None):
        self.config = config
        self.rng = rng if rng is not None else random.Random()
        self.timeline = timeline
        self.rest = neutral(config)
        # A fallback timeline preserves useful standalone simulation behavior.
        if timeline is None:
            phrases = ((0.5, 20.0),)
        else:
            phrases = timeline.phrases
        self.events = []
        available_until = -math.inf
        for start, end in phrases:
            span = max(0.0, end - start)
            if span < 0.85:
                continue
            # Reserve phrase margins and avoid overlap so every gesture returns cleanly.
            duration = self.rng.uniform(0.68, 0.92)
            low = max(start + 0.12, available_until + 0.12)
            high = end - duration - 0.12
            if high < low:
                continue
            event_start = self.rng.uniform(low, high)
            kind = self.rng.choices(("head", "left", "right", "both"), (4, 3, 3, 1))[0]
            self.events.append((event_start, event_start + duration, kind))
            available_until = event_start + duration
        self.events.sort()
        self._targets = {}
        for start, end, kind in self.events:
            names = {
                "head": ("head",),
                "left": ("left_arm",),
                "right": ("right_arm",),
                "both": ("left_arm", "right_arm"),
            }[kind]
            for name in names:
                self._targets[(start, end, name)] = (
                    self.config.servos[name].talk_amplitude * self.rng.uniform(0.55, 0.9),
                    self.rng.choice((-1, 1)),
                )
        self.next_blink = self.rng.uniform(1.2, 2.8)
        self.blink_started = -10.0

    def frame(self, elapsed):
        pose = dict(self.rest)
        active = None
        # Gestures move out and return within each selected speech interval.
        for start, end, kind in self.events:
            if start <= elapsed <= end:
                active = (start, end, kind)
                break
        if active:
            start, end, kind = active
            duration = end - start
            out = min(0.28, duration * 0.34)
            back = min(0.3, duration * 0.34)
            local = elapsed - start
            if local < out:
                shape = _minimum_jerk(local / out)
            elif local > duration - back:
                shape = 1 - _minimum_jerk((local - duration + back) / back)
            else:
                shape = 1.0
            names = {
                "head": ("head",),
                "left": ("left_arm",),
                "right": ("right_arm",),
                "both": ("left_arm", "right_arm"),
            }[kind]
            for name in names:
                spec = self.config.servos[name]
                key = (start, end, name)
                amp, sign = self._targets[key]
                pose[name] = spec.clamp(self.rest[name] + sign * amp * shape)
        if elapsed >= self.next_blink:
            self.blink_started = elapsed
            self.next_blink = elapsed + self.rng.uniform(2.0, 4.5)
        gaze = max(-1, min(1, (pose["head"] - self.config.servos["head"].neutral) / 30))
        return pose, Eye(blink_opening(elapsed, self.blink_started), gaze)


class ListeningMotion:
    """Quiet attentive pose with occasional restrained, held head shifts."""

    def __init__(self, config, rng=None, initial_pose=None):
        self.config = config
        self.rng = rng if rng is not None else random.Random()
        self.rest = neutral(config)
        self.shifts = []
        at = self.rng.uniform(2.0, 4.0)
        while at < 30:
            out = self.rng.uniform(0.35, 0.55)
            hold = self.rng.uniform(1.5, 3.0)
            back = self.rng.uniform(0.4, 0.6)
            self.shifts.append(
                (
                    at,
                    at + out,
                    at + out + hold,
                    at + out + hold + back,
                    self.rng.choice((-1, 1)) * self.rng.uniform(0.45, 1),
                )
            )
            at += self.rng.uniform(5.0, 9.0)

    def frame(self, elapsed):
        pose = dict(self.rest)
        head = self.config.servos["head"]
        for start, reached, release, end, direction in self.shifts:
            if start <= elapsed <= end:
                if elapsed < reached:
                    fraction = _minimum_jerk((elapsed - start) / (reached - start))
                elif elapsed <= release:
                    fraction = 1.0
                else:
                    fraction = 1 - _minimum_jerk((elapsed - release) / (end - release))
                pose["head"] = head.clamp(
                    self.rest["head"] + direction * min(4.0, head.talk_amplitude) * fraction
                )
                break
        gaze = max(-1, min(1, (pose["head"] - head.neutral) / 30))
        return pose, Eye(gaze=gaze)


def render_eye(eye, width=128, height=32):
    """Rasterize an expressive, clipped oval eye into SSD1306 page-packed bytes."""
    if width <= 0 or height <= 0 or height % 8:
        raise ValueError("eye raster dimensions must be positive and height divisible by 8")
    raster = bytearray(width * height // 8)

    def normalized(value, low, high, default):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return default
        if not math.isfinite(value):
            return default
        return max(low, min(high, value))

    opening = normalized(eye.opening, 0.0, 1.0, 1.0)
    if opening == 0.0:
        return bytes(raster)
    gaze_x = normalized(eye.gaze, -1.0, 1.0, 0.0)
    gaze_y = normalized(eye.gaze_y, -1.0, 1.0, 0.0)
    eye_width = normalized(eye.width, 0.5, 1.5, 1.0)
    upper_lid = normalized(eye.upper_lid, 0.0, 1.0, 0.0)
    lower_lid = normalized(eye.lower_lid, 0.0, 1.0, 0.0)
    rx = min(width * 0.48, 28 * eye_width)
    # Keep the eye's oval outline stable while the lids cover its aperture.
    ry = min(height * 0.48, 12.0)
    cx = width / 2 + gaze_x * min(12, max(0, width / 2 - rx))
    cy = (height - 1) / 2 + gaze_y * min(3, max(0, height / 4))
    for y in range(height):
        v = (y - cy) / ry
        if abs(v) <= 1:
            half = rx * math.sqrt(max(0, 1 - v * v))
            for x in range(max(0, math.ceil(cx - half)), min(width, math.floor(cx + half) + 1)):
                # Curved lid edges follow the oval, giving expression without
                # changing the underlying eye outline into a flat rectangle.
                horizontal = (x - cx) / rx
                curve = math.sqrt(max(0.0, 1 - horizontal * horizontal))
                upper_coverage = 1 - opening * (1 - upper_lid)
                lower_coverage = 1 - opening * (1 - lower_lid)
                upper_edge = cy - ry * curve * (1 - upper_coverage)
                lower_edge = cy + ry * curve * (1 - lower_coverage)
                if y < upper_edge or y > lower_edge:
                    continue
                raster[x + width * (y // 8)] |= 1 << (y % 8)
    return bytes(raster)
