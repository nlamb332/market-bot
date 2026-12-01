"""Pure choreography functions, independent of wall clocks and hardware."""

import math
import random
from dataclasses import dataclass

from .trajectory import HEAD_SPEED_SCALES, TravelProfile

IDLE_ACTIVITY_SCALE = 0.5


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
        # Held goals let the motor planner use the tested travel speeds instead
        # of tracking a slow sine wave through thousands of small corrections.
        if 0.35 <= local < 1.25:
            offset = config.startup_amplitude
        elif 2.25 <= local < 3.25:
            offset = -config.startup_amplitude
        else:
            offset = 0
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
        elif local < 0.72:
            fraction = 1
        else:
            fraction = 0
        pose[name] = config.servos[name].clamp(
            pose[name] + (config.wake_angle - pose[name]) * fraction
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
    """Frequent arm-led gestures inside speech phrases, with held poses and short rests."""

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
        self._targets = {}
        self._return_at = {}
        self._names = {}
        # Every event moves an arm; paired gestures double each arm's activity.
        # Alternate each joint's direction so both endpoints are actually used.
        directions = {name: self.rng.choice((-1, 1)) for name in config.servos}
        available_until = -math.inf
        patterns = ("both", "left", "both", "right")
        for start, end in phrases:
            event_start = max(start + 0.04, available_until + 0.06)
            while event_start < end - 0.08:
                kind = patterns[len(self.events) % len(patterns)]
                names = {
                    "left": ("left_arm",),
                    "right": ("right_arm",),
                    "both": ("left_arm", "right_arm"),
                }[kind]
                if len(self.events) % 3 == 0:
                    names += ("head",)
                targets, travels = {}, {}
                for name in names:
                    spec = config.servos[name]
                    amplitude = spec.talk_amplitude
                    if name == "head":
                        amplitude *= self.rng.uniform(0.55, 1.0)
                    sign = directions[name]
                    target = spec.clamp(self.rest[name] + sign * amplitude)
                    targets[name] = (amplitude, sign)
                    # Reserve enough time for the slowest allowed head move;
                    # arms only speed up, so their existing budget still fits.
                    scale = min(HEAD_SPEED_SCALES) if name == "head" else 1.0
                    travels[name] = TravelProfile(
                        self.rest[name], target, spec, speed_scale=scale
                    ).duration
                # Budget both trips plus a visible hold and frame-rounding slack.
                # Never shrink a full gesture just to squeeze it into a short tail.
                duration = max(self.rng.uniform(0.80, 0.92), 2 * max(travels.values()) + 0.16)
                event_end = event_start + duration
                if event_end > end - 0.04:
                    break
                self.events.append((event_start, event_end, kind))
                self._names[(event_start, event_end)] = names
                for name in names:
                    key = (event_start, event_end, name)
                    self._targets[key] = targets[name]
                    self._return_at[key] = event_end - travels[name] - 0.06
                    directions[name] *= -1
                available_until = event_end
                event_start = available_until + self.rng.uniform(0.05, 0.10)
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
            names = self._names[(start, end)]
            for name in names:
                spec = self.config.servos[name]
                key = (start, end, name)
                amp, sign = self._targets[key]
                if elapsed < self._return_at[key]:
                    pose[name] = spec.clamp(self.rest[name] + sign * amp)
        if elapsed >= self.next_blink:
            self.blink_started = elapsed
            self.next_blink = elapsed + self.rng.uniform(2.0, 4.5)
        gaze = max(-1, min(1, (pose["head"] - self.config.servos["head"].neutral) / 30))
        return pose, Eye(blink_opening(elapsed, self.blink_started), gaze)


@dataclass(frozen=True)
class IdleGesture:
    return_at: float
    end: float
    targets: dict[str, float]
    origins: dict[str, float]
    return_to_start: bool


class IdleMotion:
    """Direct head steps and arm gestures at half the previous idle frequency."""

    def __init__(self, config, rng=None, initial_pose=None):
        self.config = config
        self.rng = rng if rng is not None else random.Random()
        self.rest = neutral(config)
        self.next_at = self.rng.uniform(1.5, 2.5)
        self.active = None
        self.gesture_count = 0
        self.arm_pose = {
            name: spec.clamp((initial_pose or {}).get(name, spec.neutral))
            for name, spec in config.servos.items()
            if name != "head"
        }
        head = config.servos["head"]
        self.head_angle = head.clamp((initial_pose or self.rest)["head"])
        self.head_direction = -1
        self.head_next_at = self.next_at
        low, high = head.clamp(45), head.clamp(135)
        self.head_stops = [low]
        while self.head_stops[-1] + 30 < high:
            self.head_stops.append(self.head_stops[-1] + 30)
        if high > low:
            self.head_stops.append(high)

    def _step_head(self, elapsed):
        if elapsed < self.head_next_at or len(self.head_stops) < 2:
            return
        if self.head_angle <= self.head_stops[0]:
            self.head_direction = 1
        elif self.head_angle >= self.head_stops[-1]:
            self.head_direction = -1
        candidates = [
            angle
            for angle in self.head_stops
            if (angle - self.head_angle) * self.head_direction > 0
        ]
        if not candidates:
            return
        target = min(candidates, key=lambda angle: abs(angle - self.head_angle))
        self.head_angle = target
        self.head_next_at = elapsed + 5.0

    def frame(self, elapsed):
        # Slow event scheduling, not the speed of an individual motor move.
        elapsed *= IDLE_ACTIVITY_SCALE
        pose = dict(self.rest)
        self._step_head(elapsed)
        pose["head"] = self.head_angle
        if self.active is not None and elapsed >= self.active.end:
            self.arm_pose.update(
                self.active.origins if self.active.return_to_start else self.active.targets
            )
            self.active = None
            self.next_at = elapsed + self.rng.uniform(2.5, 4.5)
        pose.update(self.arm_pose)
        if self.active is None and elapsed >= self.next_at:
            # Give each joint a recurring turn; random selection can leave a
            # particular arm (or the head) still for an entire short observation.
            patterns = (("left_arm",), ("right_arm",), ("left_arm", "right_arm"))
            names = patterns[self.gesture_count % len(patterns)]
            self.gesture_count += 1
            targets = {}
            origins = {name: self.arm_pose[name] for name in names}
            travel = 0.0
            for name in names:
                spec = self.config.servos[name]
                # Idle targets have their own envelope, independent of the
                # talking amplitude; calibrated joint limits still apply.
                cap = 40.0
                amplitude = self.rng.uniform(15.0, cap)
                target = spec.clamp(self.rest[name] + self.rng.choice((-1, 1)) * amplitude)
                if abs(target - origins[name]) < min(3.0, cap):
                    low, high = spec.clamp(self.rest[name] - cap), spec.clamp(self.rest[name] + cap)
                    target = max((low, high), key=lambda angle: abs(angle - origins[name]))
                targets[name] = target
                travel = max(travel, TravelProfile(origins[name], target, spec).duration)
            return_at = elapsed + travel + 0.04 + self.rng.uniform(0.35, 0.65)
            # Reserve the same two-trip window for both gesture types so a
            # one-way move does not trigger another gesture sooner.
            self.active = IdleGesture(
                return_at,
                return_at + travel + 0.04,
                targets,
                origins,
                self.rng.choice((True, False)),
            )
        if self.active is not None:
            returning = self.active.return_to_start and elapsed >= self.active.return_at
            pose.update(self.active.origins if returning else self.active.targets)
        return pose, Eye()


class ListeningMotion:
    """Quiet attentive pose with occasional restrained, held head shifts."""

    def __init__(self, config, rng=None, initial_pose=None):
        self.config = config
        self.rng = rng if rng is not None else random.Random()
        self.rest = neutral(config)
        self.shifts = []
        head = config.servos["head"]
        at = self.rng.uniform(2.0, 4.0)
        while at < 30:
            hold = self.rng.uniform(1.5, 3.0)
            direction = self.rng.choice((-1, 1)) * self.rng.uniform(0.45, 1)
            target = head.clamp(head.neutral + direction * min(4.0, head.talk_amplitude))
            out = (
                TravelProfile(
                    head.neutral, target, head, speed_scale=min(HEAD_SPEED_SCALES)
                ).duration
                + 0.04
            )
            back = (
                TravelProfile(
                    target, head.neutral, head, speed_scale=min(HEAD_SPEED_SCALES)
                ).duration
                + 0.04
            )
            self.shifts.append(
                (
                    at,
                    at + out,
                    at + out + hold,
                    at + out + hold + back,
                    direction,
                )
            )
            at += self.rng.uniform(5.0, 9.0)

    def frame(self, elapsed):
        pose = dict(self.rest)
        head = self.config.servos["head"]
        for start, _reached, release, end, direction in self.shifts:
            if start <= elapsed <= end:
                if elapsed <= release:
                    pose["head"] = head.clamp(
                        self.rest["head"] + direction * min(4.0, head.talk_amplitude)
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
