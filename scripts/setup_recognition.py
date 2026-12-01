#!/usr/bin/env python3
"""Apply observed Market Bot wake variants without downloads or audio changes."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from market_bot.config import DEFAULT_WAKE_ALIASES, load_config
from market_bot.responses import normalize

ROOT = Path(__file__).resolve().parents[1]


def update_config(path, backup_dir):
    path, backup_dir = Path(path), Path(backup_dir)
    config = load_config(path)
    if normalize(config.wake_phrase) != "hello market bot":
        return None
    original = path.read_bytes()
    data = json.loads(original.decode("utf-8"))
    aliases = data.setdefault("wake_aliases", list(config.wake_aliases))
    present = {normalize(alias) for alias in aliases}
    missing = [alias for alias in DEFAULT_WAKE_ALIASES if normalize(alias) not in present]
    if not missing:
        return None
    aliases.extend(missing)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".json", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, allow_nan=False)
            stream.write("\n")
        load_config(temporary)
        backup_dir.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            prefix="robot-before-wake-aliases-", suffix=".json", dir=backup_dir
        )
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(original)
        temporary.replace(path)
        return Path(name)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/robot.json")
    args = parser.parse_args()
    backup = update_config(args.config, ROOT / ".cache")
    print(
        f"Previous configuration saved to {backup}"
        if backup
        else "Wake aliases already current, or custom wake phrase retained."
    )
    config = load_config(args.config)
    print("Wake phrase:", config.wake_phrase)
    print("Accepted wake variants:", ", ".join(config.wake_aliases))


if __name__ == "__main__":
    main()
