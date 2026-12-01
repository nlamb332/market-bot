#!/usr/bin/env python3
"""Upgrade local voice settings, download a neural voice, and cache the lesson audio."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

from market_bot.config import DEFAULT_WAKE_ALIASES, load_config
from market_bot.responses import ResponseBank, normalize
from market_bot.tts import SpeechCache

ROOT = Path(__file__).resolve().parents[1]


def upgrade_config(path, backup_dir, voice=None):
    data = json.loads(path.read_text(encoding="utf-8"))
    revised = json.loads(json.dumps(data))
    aliases = revised.setdefault("wake_aliases", [])
    for alias in DEFAULT_WAKE_ALIASES:
        if normalize(alias) not in {normalize(p) for p in aliases}:
            aliases.append(alias)
    audio = revised.setdefault("audio", {})
    audio.setdefault("tts_engine", "piper")
    audio.setdefault("piper_model", "models/piper/en_US-kusal-medium.onnx")
    if voice is not None:
        audio["tts_engine"] = "piper"
        audio["piper_model"] = f"models/piper/{voice}.onnx"
    audio.setdefault("length_scale", 1.1)
    audio.setdefault("sentence_silence", 0.20)
    if revised != data:
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / "robot-before-voice-update.json"
        if not backup.exists():
            shutil.copy2(path, backup)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(revised, stream, indent=2)
                stream.write("\n")
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return revised


def ensure_voice(path):
    from piper.download_voices import download_voice

    config_path = Path(str(path) + ".json")
    if path.is_file() and path.stat().st_size > 1024 and config_path.is_file():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("audio", {}).get("sample_rate") and config.get("phoneme_id_map"):
            print(f"Piper voice already installed: {path}", flush=True)
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    voice_name = path.name.removesuffix(".onnx")
    print(f"Downloading Piper neural voice {voice_name}...", flush=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory)
        download_voice(voice_name, temporary)
        model = temporary / path.name
        config = temporary / config_path.name
        if model.stat().st_size <= 1024:
            raise RuntimeError("Voice download was incomplete")
        json.loads(config.read_text(encoding="utf-8"))
        os.replace(model, path)
        os.replace(config, config_path)


def precache_phrases(bank):
    """Return every distinct spoken response, including the rendered usage guide."""
    return list(
        dict.fromkeys(
            [
                bank.identity,
                bank.fallback,
                *[text for _, _, answers in bank.categories for text in answers],
            ]
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--voice",
        choices=("en_US-kusal-medium",),
        help="Select Kusal, keeping volume and cadence settings",
    )
    parser.add_argument("--skip-cache", action="store_true", help="Install settings/model only")
    args = parser.parse_args()
    path = ROOT / "config/robot.json"
    if not path.exists():
        shutil.copy2(ROOT / "config/robot.example.json", path)
    upgrade_config(path, ROOT / ".cache", voice=args.voice)
    config = load_config(path)
    if config.audio.tts_engine == "piper":
        model = Path(config.audio.piper_model)
        ensure_voice(model if model.is_absolute() else ROOT / model)
    if not args.skip_cache:
        bank = ResponseBank.load(ROOT / "data/responses.json", wake_phrase=config.wake_phrase)
        phrases = precache_phrases(bank)
        cache = SpeechCache(config.audio, ROOT / ".cache/speech", ROOT)
        for index, text in enumerate(phrases, 1):
            print(f"Preparing speech {index}/{len(phrases)}...", flush=True)
            cache.prepare(text)
    print(
        "Voice setup complete. Existing joint settings and mixer routing were preserved.",
        flush=True,
    )


if __name__ == "__main__":
    main()
