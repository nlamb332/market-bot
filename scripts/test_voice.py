#!/usr/bin/env python3
"""Play a voice sample through the HAT without moving any servos or eyes."""

import argparse
import threading
from pathlib import Path

from market_bot.audio import Speech
from market_bot.config import load_config
from market_bot.responses import ResponseBank

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (
    "Marketing strategy is broken into targeting and positioning: "
    "who are we for, and why are we better? "
    "A positioning statement includes the strategic target, frame of reference, "
    "value proposition, and reasons to believe."
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--text", help="Read custom text")
    group.add_argument(
        "--guide", action="store_true", help="Read the introduction and all categories"
    )
    group.add_argument(
        "--lesson", action="append", help="Read a lesson ID; repeat for multiple lessons"
    )
    args = parser.parse_args()
    config_path = ROOT / "config/robot.json"
    config = load_config(
        config_path if config_path.exists() else ROOT / "config/robot.example.json"
    )
    bank = ResponseBank.load(ROOT / "data/responses.json", wake_phrase=config.wake_phrase)
    if args.lesson:
        unknown = set(args.lesson) - bank.lessons.keys()
        if unknown:
            parser.error("Unknown lesson IDs: " + ", ".join(sorted(unknown)))
        texts = [bank.lessons[key]["value"] for key in args.lesson]
    else:
        texts = [bank.identity if args.guide else args.text or SAMPLE]
    speech = Speech(config.audio, ROOT / ".cache/speech", ROOT)
    for text in texts:
        print(text, flush=True)
        speech.play(speech.prepare(text), threading.Event(), lambda: None)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Voice sample stopped.")
