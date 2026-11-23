#!/usr/bin/env python3
"""Single-joint pose check; retains wiring, respects configured limits, then releases."""

import argparse
import math
import time
from pathlib import Path

from market_bot.config import load_config
from market_bot.ownership import ControllerLock

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joint", choices=("head", "left_arm", "right_arm"))
    parser.add_argument("angle", type=float)
    parser.add_argument("--hold", type=float, default=2)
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
        print("This positioning command can move quickly. Ctrl+C releases the outputs.")
        pwm.channels[spec.channel].duty_cycle = count << 4
        time.sleep(args.hold)
    finally:
        try:
            if pwm is not None:
                try:
                    pwm.channels[spec.channel].duty_cycle = 0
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
