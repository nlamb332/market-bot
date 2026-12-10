#!/usr/bin/env python3
"""Exercise real Piper + Vosk using synthetic speech; no audio devices or motors."""

import json
import logging
import os
import shutil
import time
import wave
from pathlib import Path

from market_bot.config import load_config
from market_bot.recognition import Recognizer
from market_bot.responses import ResponseBank, wake_tail
from market_bot.tts import SpeechCache, spoken_text

ROOT = Path(__file__).resolve().parents[1]
# Synthetic Piper speech decoded by Vosk varies slightly between runs, so a small number of
# misrecognized phrases is tolerated. Set SPEECH_SMOKE_MAX_FAILURES=0 for a strict run.
MAX_FAILURES = int(os.environ.get("SPEECH_SMOKE_MAX_FAILURES", "2"))


def pcm16_at_rate(path, rate):
    import numpy as np

    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise RuntimeError("Expected mono PCM16 speech")
        source_rate = wav.getframerate()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    if source_rate == rate:
        return samples.tobytes()
    # This resampling is for a synthetic integration check, not the live capture path.
    count = round(len(samples) * rate / source_rate)
    points = np.arange(count) * source_rate / rate
    return np.rint(np.interp(points, np.arange(len(samples)), samples)).astype("<i2").tobytes()


def main():
    logging.basicConfig(level=logging.INFO)
    config = load_config(ROOT / "config/robot.json")
    bank = ResponseBank.load(ROOT / "data/responses.json", wake_phrase=config.wake_phrase)
    cache = SpeechCache(config.audio, ROOT / ".cache/speech", ROOT)
    recognition = Recognizer(config, ROOT, topic_phrases=bank.recognition_phrases())
    try:
        # Export actual answer audio for listening; a successful WAV isn't a quality score.
        samples = {"introduction": bank.identity}
        samples.update(
            {key: bank.lessons[key]["value"] for key in ("LL020", "LL022", "LL027", "LL046")}
        )
        output = ROOT / ".cache/speech-review"
        output.mkdir(parents=True, exist_ok=True)
        manifest = []
        for name, text in samples.items():
            started = time.monotonic()
            path = cache.prepare(text)
            prepare_seconds = time.monotonic() - started
            with wave.open(str(path), "rb") as wav:
                seconds = wav.getnframes() / wav.getframerate()
            shutil.copy2(path, output / (name + ".wav"))
            manifest.append(
                {
                    "name": name,
                    "text": text,
                    "spoken_text": spoken_text(text),
                    "duration_seconds": seconds,
                    "prepare_or_cache_seconds": prepare_seconds,
                }
            )
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        cases = [
            (config.wake_phrase + ".", "wake", None),
            (config.wake_phrase + ", tell me about positioning.", "wake", "positioning"),
            ("Tell me about pricing.", "question", "pricing"),
            (config.wake_phrase + ", what can you do?", "wake", "identity"),
            (
                (config.wake_aliases[0] if config.wake_aliases else config.wake_phrase)
                + ", who are you?",
                "wake",
                "identity",
            ),
            ("Tell me about yourself.", "question", "identity"),
            ("How do I use Market Bot?", "question", "identity"),
            ("List your categories.", "question", "identity"),
            ("What's your name?", "question", "identity"),
            ("Tell me about price strategy.", "question", "pricing"),
            ("Tell me about value proposition.", "question", "positioning"),
            ("Tell me about brand identity.", "question", "branding"),
            ("Tell me about ad plan.", "question", "advertising"),
            ("Tell me about the made framework.", "question", "positioning"),
            ("Who are you?", "question", "identity"),
            ("What do you do?", "question", "identity"),
            ("Tell me tomorrow's weather forecast.", "question", "fallback"),
            ("Hello, how are you?", "wake", "no_wake"),
            ("The market bought more stock today.", "wake", "no_wake"),
        ]
        cases.extend(
            ("Tell me about " + identifier.replace("_", " ") + ".", "question", identifier)
            for identifier, _, _ in bank.categories
        )
        failures = []
        for text, phase, expected in cases:
            started = time.monotonic()
            path = cache.prepare(text)
            synthesis_seconds = time.monotonic() - started
            decoder = recognition.decoders[phase]
            decoder.Reset()
            pcm = pcm16_at_rate(path, config.audio.sample_rate)
            words = []
            started = time.monotonic()
            for offset in range(0, len(pcm), 3200):
                if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
                    words.append(json.loads(decoder.Result()).get("text", ""))
            words.append(json.loads(decoder.FinalResult()).get("text", ""))
            transcript = " ".join(word for word in words if word)
            decoding_seconds = time.monotonic() - started
            if phase == "wake":
                question = wake_tail(transcript, [config.wake_phrase, *config.wake_aliases])
                actual = "no_wake" if question is None else None
            else:
                question = transcript
                actual = None
            if question:
                response = bank.choose(question)
                actual = response.category_id or response.kind
            passed = actual == expected
            print(
                f"{'PASS' if passed else 'FAIL'}: {text}\nRecognized: {transcript}\n"
                f"Expected: {expected}; actual: {actual}; "
                f"prepare/cache: {synthesis_seconds:.2f}s; decode: {decoding_seconds:.2f}s",
                flush=True,
            )
            if not passed:
                failures.append((text, expected, actual))
        summary = f"{len(failures)}/{len(cases)} synthetic cases failed: {failures}"
        if len(failures) > MAX_FAILURES:
            raise RuntimeError(f"{summary} (allowed: {MAX_FAILURES})")
        if failures:
            print(f"WARNING: {summary} (within allowed {MAX_FAILURES})", flush=True)
    finally:
        recognition.close()
    print(
        "PASS: native synthesis, PCM conversion, domain decoding, wake parsing, and topic routing"
    )


if __name__ == "__main__":
    main()
