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
    fraction = ease(elapsed / 0.4) if elapsed < 0.4 else 1.0
    if elapsed > 0.8:
        fraction = 1 - ease((elapsed - 0.8) / 0.4)
    for name in ("left_arm", "right_arm"):
        pose[name] += (config.wake_angle - pose[name]) * fraction
    return pose


@dataclass(frozen=True)
class Eye:
    opening: float = 1.0
    gaze: float = 0.0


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
    """Pick spaced targets; interpolate between them, never randomize each frame."""

    def __init__(self, config, rng=None):
        self.config = config
        self.rng = rng if rng is not None else random.Random()
        self.tracks = {}
        for name, value in neutral(config).items():
            self.tracks[name] = [value, value, 0.0, 0.0, self.rng.uniform(0.1, 0.5)]
        self.next_blink = self.rng.uniform(1.2, 2.8)
        self.blink_started = -10.0

    def frame(self, elapsed):
        pose = {}
        for name, track in self.tracks.items():
            origin, target, started, duration, due = track
            current = (
                target
                if duration == 0
                else origin + (target - origin) * ease((elapsed - started) / duration)
            )
            if elapsed >= due:
                spec = self.config.servos[name]
                amplitude = self.rng.uniform(0.4, 1.0) * spec.talk_amplitude
                # Alternate sides to avoid a long run of nearly identical targets.
                direction = -1 if target > spec.neutral else 1
                target = spec.clamp(spec.neutral + direction * amplitude)
                duration = max(0.3, abs(target - current) / self.rng.uniform(45, 75))
                pause = (
                    self.rng.uniform(0.35, 0.9) if name == "head" else self.rng.uniform(0.9, 1.8)
                )
                self.tracks[name] = [current, target, elapsed, duration, elapsed + duration + pause]
            pose[name] = self.config.servos[name].clamp(current)
        if elapsed >= self.next_blink:
            self.blink_started = elapsed
            self.next_blink = elapsed + self.rng.uniform(2.0, 4.5)
        gaze = max(-1, min(1, (pose["head"] - self.config.servos["head"].neutral) / 30))
        return pose, Eye(blink_opening(elapsed, self.blink_started), gaze)


def render_eye(eye, width=128, height=32):
    """SSD1306 horizontal-addressed, page-packed raster; no external font files."""
    raster = bytearray(width * height // 8)
    cx = width / 2 + max(-1, min(1, eye.gaze)) * 12
    cy, ry, rx = (height - 1) / 2, max(1, 12 * eye.opening), 28
    for y in range(height):
        v = (y - cy) / ry
        if abs(v) <= 1:
            half = rx * math.sqrt(max(0, 1 - v * v))
            for x in range(max(0, math.ceil(cx - half)), min(width, math.floor(cx + half) + 1)):
                raster[x + width * (y // 8)] |= 1 << (y % 8)
    return bytes(raster)
