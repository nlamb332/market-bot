"""Bound commanded joint speed and acceleration across choreography changes.

These are open-loop command limits, not measurements of servo shaft motion.
The PWM backend still quantizes angles to the PCA9685's physical resolution.
"""

import math
import random

ARM_SPEED_SCALES = (1.0, 1.2, 1.4, 1.6, 1.8, 2.0)
HEAD_SPEED_SCALES = (0.5, 0.7, 0.9)
MOTION_SPEED_SCALES = {
    "head": HEAD_SPEED_SCALES,
    "left_arm": ARM_SPEED_SCALES,
    "right_arm": ARM_SPEED_SCALES,
}


class TravelProfile:
    """A finite move with brief cosine velocity ramps and a constant-speed middle."""

    def __init__(self, start, target, spec, *, speed_scale=1.0):
        if not math.isfinite(speed_scale) or speed_scale <= 0:
            raise ValueError("Speed scale must be finite and positive")
        self.speed_scale = speed_scale
        speed_limit = spec.max_speed * speed_scale
        self.start, self.target = start, spec.clamp(target)
        self.distance = abs(self.target - start)
        self.direction = 1 if self.target >= start else -1
        if not self.distance:
            self.speed = self.ramp = self.duration = 0.0
            return
        # Very short moves may not reach cruise speed under the acceleration bound.
        self.speed = min(
            speed_limit, math.sqrt(2 * self.distance * spec.max_acceleration / math.pi)
        )
        preferred_ramp = min(0.04, self.distance / speed_limit / 2)
        self.ramp = max(preferred_ramp, self.speed * math.pi / (2 * spec.max_acceleration))
        self.duration = self.distance / self.speed + self.ramp

    def sample(self, elapsed):
        if elapsed <= 0:
            return self.start, 0.0
        if elapsed >= self.duration:
            return self.target, 0.0
        if elapsed < self.ramp:
            phase = math.pi * elapsed / self.ramp
            distance = self.speed / 2 * (elapsed - self.ramp / math.pi * math.sin(phase))
            velocity = self.speed / 2 * (1 - math.cos(phase))
        elif elapsed <= self.duration - self.ramp:
            distance = self.speed * (elapsed - self.ramp / 2)
            velocity = self.speed
        else:
            remaining = self.duration - elapsed
            phase = math.pi * remaining / self.ramp
            distance = self.distance - self.speed / 2 * (
                remaining - self.ramp / math.pi * math.sin(phase)
            )
            velocity = self.speed / 2 * (1 - math.cos(phase))
        distance = min(self.distance, max(0.0, distance))
        return self.start + self.direction * distance, self.direction * velocity


class PoseLimiter:
    def __init__(self, config, *, speed_choices=None, rng=None):
        self.config = config
        self.speed_choices = speed_choices or {}
        self.rng = rng if rng is not None else random.Random()
        self.speed_scales = dict.fromkeys(config.servos, 1.0)
        self.pose = {name: spec.neutral for name, spec in config.servos.items()}
        self.velocity = {name: 0.0 for name in config.servos}
        self.profiles = {name: None for name in config.servos}
        self.elapsed = {name: 0.0 for name in config.servos}

    def step(self, targets, elapsed, *, servo_specs=None, direct_joints=()):
        if not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("Frame interval must be finite and nonnegative")
        # A delayed worker must not issue a large catch-up position jump.
        dt = min(elapsed, 0.02)
        if dt == 0:
            return self.pose.copy()
        for name, base_spec in self.config.servos.items():
            spec = (servo_specs or {}).get(name, base_spec)
            target = spec.clamp(targets[name])
            if name in direct_joints:
                # A direct position command is held by the servo's own controller.
                self.pose[name] = target
                self.velocity[name] = 0.0
                self.profiles[name] = None
                self.elapsed[name] = 0.0
                continue
            profile = self.profiles[name]
            if profile is None:
                if target == self.pose[name]:
                    self.velocity[name] = 0.0
                    continue
                # Draw once for a new move, never on a frame or a held target.
                scale = self.rng.choice(self.speed_choices.get(name, (1.0,)))
                self.speed_scales[name] = scale
                profile = TravelProfile(self.pose[name], target, spec, speed_scale=scale)
                self.profiles[name] = profile
                self.elapsed[name] = 0.0
            # Finish this short move before accepting the latest target. This
            # preserves a continuous velocity across state changes and avoids
            # repeatedly restarting a slow filter while a gesture is in flight.
            self.elapsed[name] += dt
            position, velocity = profile.sample(self.elapsed[name])
            self.pose[name], self.velocity[name] = spec.clamp(position), velocity
            if self.elapsed[name] >= profile.duration:
                self.profiles[name] = None
        return self.pose.copy()

    def at_rest(self, target):
        return all(
            self.profiles[name] is None
            and abs(self.pose[name] - value) < 0.1
            and abs(self.velocity[name]) < 0.5
            for name, value in target.items()
        )
