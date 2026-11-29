"""Bound commanded joint speed and acceleration across choreography changes.

These are open-loop command limits, not measurements of servo shaft motion.
The PWM backend still quantizes angles to the PCA9685's physical resolution.
"""

import math


class PoseLimiter:
    def __init__(self, config):
        self.config = config
        self.pose = {name: spec.neutral for name, spec in config.servos.items()}
        self.velocity = {name: 0.0 for name in config.servos}

    def step(self, targets, elapsed):
        if not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("Frame interval must be finite and nonnegative")
        # A delayed worker must not issue a large catch-up position jump.
        dt = min(elapsed, 0.04)
        if dt == 0:
            return self.pose.copy()
        for name, spec in self.config.servos.items():
            target = spec.clamp(targets[name])
            position, velocity = self.pose[name], self.velocity[name]
            # Critically damped tracking gives a gentle arrival without long,
            # constant-speed microsteps. State survives every mode transition.
            acceleration = 100 * (target - position) - 20 * velocity
            acceleration = max(-spec.max_acceleration, min(spec.max_acceleration, acceleration))
            next_velocity = max(-spec.max_speed, min(spec.max_speed, velocity + acceleration * dt))
            next_position = position + next_velocity * dt
            bounded = spec.clamp(next_position)
            # Soft travel limits take precedence over acceleration on a stop.
            if bounded != next_position:
                next_velocity = 0.0
            self.pose[name], self.velocity[name] = bounded, next_velocity
        return self.pose.copy()

    def at_rest(self, target):
        return all(
            abs(self.pose[name] - value) < 0.1 and abs(self.velocity[name]) < 0.5
            for name, value in target.items()
        )
