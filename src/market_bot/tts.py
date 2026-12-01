"""Offline neural speech with sentence boundaries and a voice-aware WAV cache."""

import hashlib
import importlib.metadata
import json
import logging
import re
import subprocess
import tempfile
import wave
from pathlib import Path

LOG = logging.getLogger(__name__)
PRONUNCIATIONS = {
    "ADPLAN": "ad plan",
    "MADE": "made",
    "CLV": "customer lifetime value",
    "TAM": "total addressable market",
    "SOM": "serviceable obtainable market",
    "B2B": "business to business",
}


def spoken_text(text):
    """Expand course acronyms only for synthesis; stored lesson values stay intact."""
    return re.sub(
        r"\b(?:" + "|".join(PRONUNCIATIONS) + r")\b",
        lambda match: PRONUNCIATIONS[match.group()],
        text,
    )


def valid_wav(path):
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            if (
                frames <= 0
                or wav.getsampwidth() != 2
                or wav.getnchannels() != 1
                or wav.getcomptype() != "NONE"
            ):
                return False
            frame_size = wav.getsampwidth() * wav.getnchannels()
            remaining = frames
            while remaining:
                count = min(remaining, 32768)
                data = wav.readframes(count)
                if len(data) != count * frame_size:
                    return False
                remaining -= count
            return True
    except (OSError, EOFError, wave.Error):
        return False


class SpeechCache:
    def __init__(self, config, cache_dir, project_root):
        self.config = config
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        model = Path(config.piper_model)
        self.model_path = model if model.is_absolute() else Path(project_root) / model
        self.voice = None
        self._model_signature = None

    def validate(self):
        if self.config.tts_engine == "piper":
            for path in (self.model_path, Path(str(self.model_path) + ".json")):
                if not path.is_file() or path.stat().st_size == 0:
                    raise RuntimeError(
                        "Piper voice is missing; run .venv/bin/python scripts/setup_voice.py"
                    )
            importlib.metadata.version("piper-tts")

    def _signature(self):
        if self._model_signature is None:
            # Hash once per process, so changing the voice at the same path invalidates old speech.
            digest = hashlib.sha256()
            for path in (self.model_path, Path(str(self.model_path) + ".json")):
                with path.open("rb") as stream:
                    while block := stream.read(1024 * 1024):
                        digest.update(block)
            self._model_signature = digest.hexdigest()
        return self._model_signature

    def prepare(self, text):
        text = spoken_text(text)
        settings = {"format": 2, "engine": self.config.tts_engine, "text": text}
        if self.config.tts_engine == "piper":
            self.validate()
            settings.update(
                voice=self._signature(),
                version=importlib.metadata.version("piper-tts"),
                length_scale=self.config.length_scale / self.config.speech_rate,
                sentence_silence=self.config.sentence_silence / self.config.speech_rate,
            )
        else:
            settings.update(
                voice=self.config.voice,
                words_per_minute=round(self.config.words_per_minute * self.config.speech_rate),
            )
        key = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / (key + ".wav")
        if valid_wav(path):
            return path
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.cache_dir, suffix=".wav", delete=False
            ) as stream:
                temporary = Path(stream.name)
            if self.config.tts_engine == "piper":
                self._piper(text, temporary)
            else:
                subprocess.run(
                    [
                        "espeak-ng",
                        "-v",
                        self.config.voice,
                        "-s",
                        str(round(self.config.words_per_minute * self.config.speech_rate)),
                        "-a",
                        "100",
                        "-w",
                        str(temporary),
                        "--",
                        text,
                    ],
                    check=True,
                    timeout=60,
                )
            if not valid_wav(temporary):
                raise RuntimeError("Speech synthesis did not produce a valid nonempty mono WAV")
            temporary.replace(path)
            return path
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _piper(self, text, destination):
        from piper import PiperVoice, SynthesisConfig

        if self.voice is None:
            LOG.info("Loading Piper neural voice: %s", self.model_path.name)
            self.voice = PiperVoice.load(str(self.model_path), use_cuda=False)
        synthesis = SynthesisConfig(length_scale=self.config.length_scale / self.config.speech_rate)
        chunks = iter(self.voice.synthesize(text, syn_config=synthesis))
        first = next(chunks, None)
        if first is None:
            raise RuntimeError("Piper returned no speech")
        with wave.open(str(destination), "wb") as wav:
            wav.setframerate(first.sample_rate)
            wav.setsampwidth(first.sample_width)
            wav.setnchannels(first.sample_channels)
            wav.writeframes(first.audio_int16_bytes)
            silence = b"\0" * (
                round(first.sample_rate * self.config.sentence_silence / self.config.speech_rate)
                * first.sample_width
                * first.sample_channels
            )
            for chunk in chunks:
                if (chunk.sample_rate, chunk.sample_width, chunk.sample_channels) != (
                    first.sample_rate,
                    first.sample_width,
                    first.sample_channels,
                ):
                    raise RuntimeError("Piper changed format between sentences")
                wav.writeframes(silence)
                wav.writeframes(chunk.audio_int16_bytes)
