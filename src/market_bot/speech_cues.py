"""Small, cached energy timelines for speech driven eye motion.

These cues describe audible energy and pauses in a WAV file. They do not
identify words or align motion with the meaning of speech.
"""

import math
import sys
import wave
from array import array
from functools import lru_cache
from pathlib import Path

_BASE_HOP_SECONDS = 0.04
_MAX_POINTS = 120_000
_READ_FRAMES = 8_192


class SpeechTimeline:
    """Compact RMS timeline built once from a supported PCM WAV file."""

    def __init__(self, duration=0.0, hop_seconds=_BASE_HOP_SECONDS, energy=()):
        self.duration = max(0.0, float(duration))
        self.hop_seconds = max(0.001, float(hop_seconds))
        self._energy = array("f", energy)
        self._active = bytearray()
        self._emphasis = array("f")
        self._build_cues()

    @classmethod
    def from_wav(cls, path):
        """Read bounded chunks from mono PCM16 WAV; unsupported inputs are silent."""
        if not isinstance(path, (str, bytes, Path)):
            return cls()
        try:
            normalized = str(Path(path).resolve())
            stat = Path(normalized).stat()
            if not Path(normalized).is_file():
                return cls()
            return _cached_wav_timeline(normalized, stat.st_mtime_ns, stat.st_size)
        except (OSError, ValueError, TypeError):
            return cls()

    @classmethod
    def _read_wav(cls, path):
        empty = cls()
        try:
            with wave.open(path, "rb") as wav:
                rate, frames = wav.getframerate(), wav.getnframes()
                if (
                    frames <= 0
                    or rate <= 0
                    or wav.getnchannels() != 1
                    or wav.getsampwidth() != 2
                    or wav.getcomptype() != "NONE"
                ):
                    return empty
                duration = frames / rate
                # Longer files use a wider time bucket so the cached timeline
                # stays compact while retaining coverage through the end.
                bucket_frames = max(
                    max(1, round(rate * _BASE_HOP_SECONDS)),
                    math.ceil(frames / _MAX_POINTS),
                )
                hop = bucket_frames / rate
                energies = array("f")
                bucket_sum = 0
                bucket_count = 0
                remaining = frames
                while remaining:
                    count = min(remaining, _READ_FRAMES)
                    raw = wav.readframes(count)
                    if not raw:
                        break
                    samples = array("h")
                    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
                    if samples.itemsize != 2:
                        return empty
                    if sys.byteorder != "little":
                        samples.byteswap()
                    for sample in samples:
                        bucket_sum += sample * sample
                        bucket_count += 1
                        if bucket_count == bucket_frames:
                            energies.append(math.sqrt(bucket_sum / bucket_count) / 32768.0)
                            bucket_sum = bucket_count = 0
                    remaining -= count
                if bucket_count:
                    energies.append(math.sqrt(bucket_sum / bucket_count) / 32768.0)
                return cls(duration, hop, energies)
        except (OSError, EOFError, ValueError, wave.Error):
            return empty

    def _build_cues(self):
        if not self._energy:
            return
        positive = sorted(value for value in self._energy if value > 0)
        if not positive:
            return
        # A high percentile avoids a single click setting the scale for an
        # otherwise quiet utterance, while keeping quiet speech visible.
        reference = positive[min(len(positive) - 1, int((len(positive) - 1) * 0.9))]
        threshold = max(reference * 0.08, 1.0 / 32768.0)
        self._active = bytearray(value >= threshold for value in self._energy)
        # Smooth energy over adjacent buckets, then map the quiet floor to zero.
        for index in range(len(self._energy)):
            lo, hi = max(0, index - 1), min(len(self._energy), index + 2)
            level = sum(self._energy[lo:hi]) / (hi - lo)
            self._emphasis.append(min(1.0, max(0.0, (level / reference - 0.12) / 0.88)))

    def sample(self, elapsed):
        """Return ``(paused, emphasis)`` for elapsed playback seconds."""
        try:
            elapsed = float(elapsed)
        except (TypeError, ValueError):
            return True, 0.0
        if (
            not math.isfinite(elapsed)
            or elapsed < 0
            or elapsed >= self.duration
            or not self._active
        ):
            return True, 0.0
        index = int(elapsed / self.hop_seconds)
        if index >= len(self._active):
            return True, 0.0
        return not bool(self._active[index]), float(self._emphasis[index])


@lru_cache(maxsize=48)
def _cached_wav_timeline(path, modified_ns, size):
    # Stat identity invalidates cached cues when a cached speech file changes.
    del modified_ns, size
    return SpeechTimeline._read_wav(path)
