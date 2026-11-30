#!/usr/bin/env python3
"""Single-joint pose/cycle check with optional powered hold until Ctrl+C."""

import argparse
import math
import time
from pathlib import Path

from market_bot.config import load_config
from market_bot.ownership import ControllerLock

ROOT = Path(__file__).resolve().parents[1]


def ramp_points(start, target, speed, ramp_time, decel_time=None):
    """Yield (delay, angle) near 50 Hz; speed is the cruise/peak command rate.

    Optional cosine velocity ramps end at zero velocity and acceleration. Short
    moves shorten those ramps to reserve a cruise section at the requested speed.
    An explicit decel_time preserves the requested ramp times and reduces peak
    speed if the move is too short to reach cruise speed with those ramps.
    These are commanded angles, not measured servo position or velocity.
    """
    distance = abs(target - start)
    if distance == 0:
        return
    if decel_time is None:
        accel = decel = min(ramp_time, distance / speed / 2)
        peak = speed
    else:
        accel, decel = ramp_time, decel_time
        ramp_total = accel + decel
        peak = min(speed, 2 * distance / ramp_total) if ramp_total else speed
    duration = distance / peak + (accel + decel) / 2
    steps = max(1, math.ceil(duration * 50))
    direction = 1 if target > start else -1

    def ramp_distance(elapsed, ramp):
        return peak / 2 * (elapsed - ramp / math.pi * math.sin(math.pi * elapsed / ramp))

    for step in range(1, steps + 1):
        if step == steps:
            yield duration / steps, target
            continue
        elapsed = duration * step / steps
        if elapsed < accel:
            travelled = ramp_distance(elapsed, accel)
        elif elapsed <= duration - decel:
            travelled = peak * (elapsed - accel / 2)
        else:
            travelled = distance - ramp_distance(duration - elapsed, decel)
        # Pin the endpoint and bound floating-point roundoff to the requested segment.
        angle = start + direction * min(distance, max(0, travelled))
        yield duration / steps, angle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joint", choices=("head", "left_arm", "right_arm"))
    parser.add_argument("angle", type=float)
    parser.add_argument("--hold", type=float, default=2)
    parser.add_argument(
        "--speed",
        type=float,
        help="Cruise speed in commanded deg/s (1..600); try arms 150, head 400",
    )
    parser.add_argument(
        "--start-angle", type=float, help="Assumed starting angle; defaults to configured neutral"
    )
    parser.add_argument(
        "--ramp-time",
        type=float,
        default=0,
        help="Seconds to ease velocity at each end (0..0.5); shortened for small moves",
    )
    parser.add_argument(
        "--cycles",
        type=int,
        help="Run 1..20 out-and-back cycles using one controller; requires --speed",
    )
    parser.add_argument(
        "--decreasing-decel-time",
        type=float,
        help="Override braking time only toward lower angles (0..0.5 s); short moves may lower peak speed",
    )
    parser.add_argument(
        "--keep-powered",
        action="store_true",
        help="Keep the final position powered until Ctrl+C, instead of releasing after the hold",
    )
    args = parser.parse_args()
    config_path = ROOT / "config/robot.json"
    config = load_config(
        config_path if config_path.exists() else ROOT / "config/robot.example.json"
    )
    spec = config.servos[args.joint]
    if not math.isfinite(args.angle) or not spec.min_angle <= args.angle <= spec.max_angle:
        parser.error(f"Angle must be within configured limits {spec.min_angle}..{spec.max_angle}")
    if not math.isfinite(args.hold) or not 0 < args.hold <= 10:
        parser.error("hold must be finite, positive, and at most 10 seconds")
    if args.speed is not None and (not math.isfinite(args.speed) or not 1 <= args.speed <= 600):
        parser.error("speed must be finite and between 1 and 600 degrees/second")
    if not math.isfinite(args.ramp_time) or not 0 <= args.ramp_time <= 0.5:
        parser.error("ramp-time must be finite and between 0 and 0.5 seconds")
    if args.ramp_time and args.speed is None:
        parser.error("--ramp-time requires --speed")
    if args.decreasing_decel_time is not None:
        if (
            not math.isfinite(args.decreasing_decel_time)
            or not 0 <= args.decreasing_decel_time <= 0.5
        ):
            parser.error("decreasing-decel-time must be finite and between 0 and 0.5 seconds")
        if args.speed is None:
            parser.error("--decreasing-decel-time requires --speed")
    if args.start_angle is not None and args.speed is None:
        parser.error("--start-angle requires --speed")
    if args.cycles is not None:
        if not 1 <= args.cycles <= 20:
            parser.error("cycles must be between 1 and 20")
        if args.speed is None:
            parser.error("--cycles requires --speed")
    start_angle = spec.neutral if args.start_angle is None else args.start_angle
    if not math.isfinite(start_angle) or not spec.min_angle <= start_angle <= spec.max_angle:
        parser.error(
            f"Starting angle must be within configured limits {spec.min_angle}..{spec.max_angle}"
        )
    ownership = ControllerLock()
    ownership.acquire()
    bus = pwm = None
    try:
        import board
        from adafruit_pca9685 import PCA9685

        bus = board.I2C()
        pwm = PCA9685(bus, address=config.pca_address)
        pwm.frequency = 50
        tick_us = 1_000_000 / (4096 * pwm.frequency)
        count = round(spec.pulse_us(args.angle) / tick_us)
        print(
            f"{args.joint}: channel {spec.channel}, target {args.angle:g}, pulse approximately {count * tick_us:.1f} us"
        )
        channel = pwm.channels[spec.channel]
        if args.speed is None:
            print("This positioning command can move quickly. Ctrl+C releases the outputs.")
            channel.duty_cycle = count << 4
            time.sleep(args.hold)
            final_angle = args.angle
        else:
            print(
                f"Ramping {start_angle:g} -> {args.angle:g}; requested cruise {args.speed:g} commanded deg/s."
            )
            print(
                "Starting angle is assumed, not measured; initial positioning can move quickly. "
                "Ctrl+C releases the outputs."
            )
            if args.ramp_time:
                print(
                    f"Velocity ramps: up to {args.ramp_time:g} s at each end; "
                    "speed is briefly lower during acceleration/deceleration."
                )
            last_count = round(spec.pulse_us(start_angle) / tick_us)
            channel.duty_cycle = last_count << 4
            targets = (
                [args.angle] if args.cycles is None else [args.angle, start_angle] * args.cycles
            )
            final_angle = start_angle
            for target in targets:
                print(f"Moving {final_angle:g} -> {target:g}", flush=True)
                decel = args.decreasing_decel_time if target < final_angle else None
                if decel is not None:
                    print(f"Decreasing-angle braking ramp: {decel:g} s", flush=True)
                    ramp_total = args.ramp_time + decel
                    if ramp_total:
                        peak = min(args.speed, 2 * abs(target - final_angle) / ramp_total)
                        if peak < args.speed:
                            print(
                                f"Short move: peak command rate limited to {peak:g} deg/s",
                                flush=True,
                            )
                for delay, angle in ramp_points(
                    final_angle, target, args.speed, args.ramp_time, decel
                ):
                    # Waiting before each step prevents fast catch-up jumps if the Pi is busy.
                    time.sleep(delay)
                    next_count = round(spec.pulse_us(angle) / tick_us)
                    if next_count != last_count:
                        channel.duty_cycle = next_count << 4
                        last_count = next_count
                final_angle = target
                print(f"Reached {final_angle:g}; powered hold for {args.hold:g} s", flush=True)
                time.sleep(args.hold)
        if args.keep_powered:
            print(f"Holding {final_angle:g} with servo output ON. Ctrl+C releases it.", flush=True)
            while True:
                time.sleep(0.5)
    finally:
        try:
            if pwm is not None:
                try:
                    pwm.channels[spec.channel].duty_cycle = 0
                    print(f"Channel {spec.channel} output OFF (released).", flush=True)
                finally:
                    pwm.deinit()
        finally:
            try:
                if bus is not None:
                    bus.deinit()
            finally:
                ownership.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nServo released.")
