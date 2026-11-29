"""Offline streaming recognition. No input audio is written to disk."""

import json
import logging
import time
from pathlib import Path

from .audio import Microphone
from .responses import normalize, wake_tail

LOG = logging.getLogger(__name__)

QUESTION_PREFIXES = (
    "",
    "tell me about ",
    "tell me about the ",
    "tell me something about ",
    "teach me about ",
    "give me a lesson about ",
    "explain ",
    "can you explain ",
    "what is ",
    "what are ",
    "i want to learn about ",
)


def build_grammars(config, topic_phrases):
    """Keep same-utterance wake + question support with a domain-specific language model."""
    topics = {normalize(p) for p in topic_phrases if normalize(p)} | {"who are you"}
    # Full questions/commands belong verbatim; don't teach "what is who are you".
    standalone = {
        p
        for p in topics
        if p.split()[0] in {"who", "what", "how", "introduce", "list", "help"}
        or p == "tell me about yourself"
    }
    questions = standalone | {
        prefix + topic for prefix in QUESTION_PREFIXES for topic in topics - standalone
    }
    wakes = {normalize(p) for p in (config.wake_phrase, *config.wake_aliases)}
    combined = wakes | {wake + " " + question for wake in wakes for question in questions}
    return {"wake": sorted(combined) + ["[unk]"], "question": sorted(questions) + ["[unk]"]}


class Recognizer:
    def __init__(self, config, project_root, diagnostics=False, topic_phrases=()):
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
        grammars = build_grammars(config, topic_phrases)
        words = {
            word
            for phrases in grammars.values()
            for phrase in phrases
            if phrase != "[unk]"
            for word in phrase.split()
        }
        supported = {word for word in words if self.model.vosk_model_find_word(word) >= 0}
        missing = sorted(words - supported)
        if missing:
            LOG.info("Recognition vocabulary skips model-unknown words: %s", ", ".join(missing))
        self.grammars = {
            phase: [
                phrase
                for phrase in phrases
                if phrase == "[unk]" or set(phrase.split()) <= supported
            ]
            for phase, phrases in grammars.items()
        }
        if len(self.grammars["wake"]) <= 1:
            raise RuntimeError("The speech model cannot represent any configured wake phrase")
        self.decoders = {}
        for phase, phrases in self.grammars.items():
            self.decoders[phase] = KaldiRecognizer(
                self.model, config.audio.sample_rate, json.dumps(phrases)
            )
        LOG.info(
            "Domain recognition ready: %s wake phrases, %s question phrases",
            len(self.grammars["wake"]),
            len(self.grammars["question"]),
        )
        self.microphone = Microphone(config.audio)
        self.decoder = None

    def start(self):
        self.microphone.start()

    def pause(self):
        self.microphone.set_paused(True)
        self.decoder = None

    def resume(self, phase="wake"):
        self.decoder = self.decoders[phase]
        self.decoder.Reset()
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
        # A short pause after "Hello" can make Vosk finalize it separately.
        prefixes = {
            " ".join(words[:end])
            for phrase in phrases
            for words in [normalize(phrase).split()]
            for end in range(1, len(words))
        }
        carry, carried_at = "", 0.0
        while not cancelled.is_set():
            health_check()
            final, _ = self._next()
            if final:
                now = time.monotonic()
                candidate = (carry + " " + final) if carry and now - carried_at <= 2.0 else final
                tail = wake_tail(candidate, phrases)
                if tail is not None:
                    return tail
                words = normalize(candidate).split()
                carry = max(
                    (p for p in prefixes if " ".join(words[-len(p.split()) :]) == p),
                    key=len,
                    default="",
                )
                carried_at = now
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

    def resume(self, phase="wake"):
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
