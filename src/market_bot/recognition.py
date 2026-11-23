"""Offline streaming recognition. No input audio is written to disk."""

import json
import logging
import time
from pathlib import Path

from .audio import Microphone
from .responses import wake_tail

LOG = logging.getLogger(__name__)


class Recognizer:
    def __init__(self, config, project_root, diagnostics=False):
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        model_path = Path(config.model_path)
        if not model_path.is_absolute():
            model_path = Path(project_root) / model_path
        if not (model_path / "am/final.mdl").is_file():
            raise RuntimeError(f"Vosk model missing at {model_path}; run scripts/download_model.py")
        self.config, self.diagnostics = config, diagnostics
        self.model = Model(str(model_path))
        self.recognizer_type = KaldiRecognizer
        self.microphone = Microphone(config.audio)
        self.decoder = None

    def start(self):
        self.microphone.start()

    def pause(self):
        self.microphone.set_paused(True)
        self.decoder = None

    def resume(self):
        self.decoder = self.recognizer_type(self.model, self.config.audio.sample_rate)
        self.microphone.set_paused(False)

    def _next(self):
        data = self.microphone.read()
        if data is None:
            return None, None
        if self.decoder.AcceptWaveform(data):
            text = json.loads(self.decoder.Result()).get("text", "").strip()
            if self.diagnostics and text:
                LOG.info("Recognized transcript (diagnostics enabled): %s", text)
            return text, None
        partial = json.loads(self.decoder.PartialResult()).get("partial", "").strip()
        return None, partial

    def wait_wake(self, cancelled, health_check):
        phrases = [self.config.wake_phrase, *self.config.wake_aliases]
        while not cancelled.is_set():
            health_check()
            final, _ = self._next()
            if final:
                tail = wake_tail(final, phrases)
                if tail is not None:
                    return tail
        return None

    def question(self, cancelled, health_check):
        waiting_since, speaking_since = time.monotonic(), None
        while not cancelled.is_set():
            health_check()
            final, partial = self._next()
            if final:
                return final
            now = time.monotonic()
            if partial and speaking_since is None:
                speaking_since = now
            if speaking_since is None:
                if now - waiting_since >= self.config.question_timeout:
                    return None
            elif now - speaking_since >= self.config.max_utterance_seconds:
                return json.loads(self.decoder.FinalResult()).get("text", "").strip() or None
        return None

    def close(self):
        self.microphone.close()


class TextRecognizer:
    """Interactive development mode; no microphone or speech model is loaded."""

    def __init__(self, config):
        self.config = config

    def start(self):
        pass

    def pause(self):
        pass

    def resume(self):
        pass

    def wait_wake(self, cancelled, health_check):
        while not cancelled.is_set():
            health_check()
            try:
                text = input("YOU (include Hello Market Bot): ")
            except EOFError:
                cancelled.set()
                return None
            tail = wake_tail(text, [self.config.wake_phrase, *self.config.wake_aliases])
            if tail is not None:
                return tail
        return None

    def question(self, cancelled, health_check):
        health_check()
        try:
            return input("QUESTION: ").strip() or None
        except EOFError:
            cancelled.set()
            return None

    def close(self):
        pass
