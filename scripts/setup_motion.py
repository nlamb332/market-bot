#!/usr/bin/env python3
"""Apply tested speeds and expressive arm settings, retaining pulse calibration and audio."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from market_bot.config import RobotConfig, load_config

ROOT = Path(__file__).resolve().parents[1]


def update_config(path, backup_dir, *, full_speaking_range=False):
    path, backup_dir = Path(path), Path(backup_dir)
    original = path.read_bytes()
    config = load_config(path)
    data = json.loads(original.decode("utf-8"))
    updated = json.loads(original.decode("utf-8"))
    servos = updated.setdefault("servos", {})
    for name, defaults in RobotConfig().servos.items():
        joint = servos.setdefault(name, {"channel": config.servos[name].channel})
        joint["max_speed"] = defaults.max_speed
        joint["max_acceleration"] = defaults.max_acceleration
        if name in ("left_arm", "right_arm"):
            if full_speaking_range:
                spec = config.servos[name]
                joint["talk_amplitude"] = max(
                    spec.neutral - spec.min_angle, spec.max_angle - spec.neutral
                )
                continue
            # Restrict the requested envelope without expanding a narrower
            # calibrated range. Staged validation rejects incompatible neutral/wake poses.
            joint["min_angle"] = max(45, config.servos[name].min_angle)
            joint["max_angle"] = min(135, config.servos[name].max_angle)
            joint["talk_amplitude"] = 45
    if updated == data:
        return None

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".json", delete=False
        ) as output:
            temporary = Path(output.name)
            json.dump(updated, output, indent=2, allow_nan=False)
            output.write("\n")
        load_config(temporary)
        backup_dir.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            prefix="robot-before-motion-", suffix=".json", dir=backup_dir
        )
        backup = Path(name)
        with os.fdopen(descriptor, "wb") as output:
            output.write(original)
        temporary.replace(path)
        return backup
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/robot.json")
    parser.add_argument(
        "--full-speaking-range",
        action="store_true",
        help="Use both existing arm limits for speech without changing those limits",
    )
    args = parser.parse_args()
    backup = update_config(
        args.config, ROOT / ".cache", full_speaking_range=args.full_speaking_range
    )
    print(
        f"Original configuration saved to {backup}"
        if backup
        else "Motion settings already current."
    )
    for name, spec in load_config(args.config).servos.items():
        print(
            f"{name}: channel {spec.channel}, range {spec.min_angle:g}..{spec.max_angle:g}, "
            f"cruise {spec.max_speed:g} commanded deg/s"
        )


if __name__ == "__main__":
    main()
