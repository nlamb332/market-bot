#!/usr/bin/env python3
"""Exercise real Piper + Vosk using synthetic speech; no audio devices or motors."""

import json
import logging
import wave
from pathlib import Path

from market_bot.config import load_config
from market_bot.recognition import Recognizer
from market_bot.responses import ResponseBank, wake_tail
from market_bot.tts import SpeechCache

ROOT = Path(__file__).resolve().parents[1]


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
    bank = ResponseBank.load(ROOT / "data/responses.json")
    cache = SpeechCache(config.audio, ROOT / ".cache/speech", ROOT)
    recognition = Recognizer(config, ROOT, topic_phrases=bank.recognition_phrases())
    try:
        for text, phase, expected in (
            ("Hello Market Bot.", "wake", None),
            ("Hello Market Bot, tell me about positioning.", "wake", "positioning"),
            ("Tell me about pricing.", "question", "pricing"),
        ):
            path = cache.prepare(text)
            decoder = recognition.decoders[phase]
            decoder.Reset()
            pcm = pcm16_at_rate(path, config.audio.sample_rate)
            words = []
            for offset in range(0, len(pcm), 3200):
                if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
                    words.append(json.loads(decoder.Result()).get("text", ""))
            words.append(json.loads(decoder.FinalResult()).get("text", ""))
            transcript = " ".join(word for word in words if word)
            print(f"Synthetic speech: {text}\nRecognized: {transcript}", flush=True)
            if phase == "wake":
                question = wake_tail(transcript, [config.wake_phrase, *config.wake_aliases])
                if question is None:
                    raise RuntimeError("Synthetic wake phrase was not detected")
            else:
                question = transcript
            if expected is not None and bank.choose(question).category_id != expected:
                raise RuntimeError(f"Expected {expected} from synthetic speech")
    finally:
        recognition.close()
    print(
        "PASS: native synthesis, PCM conversion, domain decoding, wake parsing, and topic routing"
    )


if __name__ == "__main__":
    main()
