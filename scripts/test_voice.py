#!/usr/bin/env python3
"""Play a voice sample through the HAT without moving any servos or eyes."""

import argparse
import threading
from pathlib import Path

from market_bot.audio import Speech
from market_bot.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--text",
        default=(
            "Marketing strategy is broken into targeting and positioning: "
            "who are we for, and why are we better? "
            "A positioning statement includes the strategic target, frame of reference, "
            "value proposition, and reasons to believe."
        ),
    )
    args = parser.parse_args()
    config = load_config(ROOT / "config/robot.json")
    speech = Speech(config.audio, ROOT / ".cache/speech", ROOT)
    speech.play(speech.prepare(args.text), threading.Event(), lambda: None)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Voice sample stopped.")
