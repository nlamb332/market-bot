"""Offline, bounded-memory phrase timing for PCM WAV speech."""

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SpeechTimeline:
    duration: float
    phrases: tuple[tuple[float, float], ...]


def _sample_values(data: bytes, width: int):
    if width == 1:
        return (value - 128 for value in data)
    if width == 2:
        return (item[0] for item in struct.iter_unpack("<h", data))
    if width == 3:

        def values():
            for offset in range(0, len(data), 3):
                value = int.from_bytes(data[offset : offset + 3], "little", signed=False)
                yield value - 0x1000000 if value & 0x800000 else value

        return values()
    if width == 4:
        return (item[0] for item in struct.iter_unpack("<i", data))
    raise ValueError(f"Unsupported PCM sample width: {width} bytes")


def analyze_wav(path) -> SpeechTimeline:
    """Find phrase-sized voiced regions using 20 ms RMS windows and quiet-gap merging."""
    window_seconds = 0.020
    quiet_gap = 0.20
    with wave.open(str(Path(path)), "rb") as wav:
        channels, width, rate, frames = (
            wav.getnchannels(),
            wav.getsampwidth(),
            wav.getframerate(),
            wav.getnframes(),
        )
        if channels < 1 or rate < 1:
            raise ValueError("WAV must have a positive channel count and sample rate")
        if wav.getcomptype() != "NONE":
            raise ValueError("Only uncompressed PCM WAV is supported")
        duration = frames / rate
        base_window_frames = max(1, round(rate * window_seconds))
        window_frames = max(base_window_frames, math.ceil(frames / 120_000))
        energies = []
        bucket_squares = bucket_samples = bucket_frames = 0
        while True:
            chunk = wav.readframes(min(window_frames - bucket_frames, 8192))
            if not chunk:
                break
            frame_bytes = width * channels
            if len(chunk) % frame_bytes:
                raise ValueError("WAV data is not frame-aligned")
            values = _sample_values(chunk, width)
            for value in values:
                bucket_squares += value * value
                bucket_samples += 1
            bucket_frames += len(chunk) // frame_bytes
            peak_sample = (1 << (8 * width - 1)) - 1
            if bucket_frames >= window_frames:
                energies.append(math.sqrt(bucket_squares / bucket_samples) / peak_sample)
                bucket_squares = bucket_samples = bucket_frames = 0
        if bucket_samples:
            peak_sample = (1 << (8 * width - 1)) - 1
            energies.append(math.sqrt(bucket_squares / bucket_samples) / peak_sample)

    peak = max(energies, default=0.0)
    # Require at least 0.2% of full scale while adapting to quieter recordings.
    threshold = max(0.002, peak * 0.08)
    voiced = [energy >= threshold for energy in energies]
    if not any(voiced):
        return SpeechTimeline(duration, ())

    spans = []
    first = previous = None
    for index, is_voiced in enumerate(voiced):
        if is_voiced:
            if first is None:
                first = index
            elif (index - previous - 1) * window_frames >= quiet_gap * rate:
                spans.append((first, previous + 1))
                first = index
            previous = index
        elif first is not None:
            gap_frames = (index - previous - 1) * window_frames
            if gap_frames / rate >= quiet_gap:
                spans.append((first, previous + 1))
                first = previous = None
    if first is not None:
        spans.append((first, previous + 1))
    phrases = tuple(
        (max(0.0, start * window_frames / rate), min(duration, end * window_frames / rate))
        for start, end in spans
    )
    return SpeechTimeline(duration, phrases)


def estimated_timeline(text: str, duration: float | None = None) -> SpeechTimeline:
    """Estimate a simulation timeline using the same 1.5–5 second duration rule."""
    if duration is None:
        duration = min(5.0, max(1.5, len(text.split()) / 3))
    duration = max(0.0, float(duration))
    return SpeechTimeline(duration, ((0.0, duration),) if duration else ())
