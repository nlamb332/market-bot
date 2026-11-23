"""Whole-phrase routing and category-level random selection."""

import json
import random
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"[^\W_]+", text, re.UNICODE))


def contains(text, phrase):
    return bool(phrase) and f" {phrase} " in f" {text} "


def wake_tail(text, phrases):
    """None means no wake; empty string means wake without a question."""
    text = normalize(text)
    for phrase in phrases:
        phrase = normalize(phrase)
        match = re.search(r"(?:^| )" + re.escape(phrase) + r"(?: |$)", text)
        if match:
            return text[match.end() :].strip()
    return None


@dataclass(frozen=True)
class Response:
    kind: str
    category_id: str | None
    text: str


class ResponseBank:
    def __init__(self, data, rng=None):
        if not isinstance(data, dict):
            raise ValueError("Response data must be an object")
        self.rng = rng if rng is not None else random.Random()
        self.identity = self._text(data.get("identity_response"), "identity_response")
        aliases = data.get("identity_triggers", ["who are you"])
        self.identity_triggers = self._phrases(aliases, "identity_triggers")
        self.fallback = self._text(data.get("fallback_response"), "fallback_response")
        categories = data.get("categories")
        if not isinstance(categories, list) or not categories:
            raise ValueError("categories must be a nonempty list")
        self.categories = []
        ids, trigger_owners = set(), {}
        for category in categories:
            if not isinstance(category, dict):
                raise ValueError("Each category must be an object")
            identifier = self._text(category.get("id"), "category id")
            if identifier in ids:
                raise ValueError(f"Duplicate category ID: {identifier}")
            ids.add(identifier)
            triggers = self._phrases(category.get("triggers"), f"{identifier}.triggers")
            responses = category.get("responses")
            if not isinstance(responses, list) or not responses:
                raise ValueError(f"{identifier}.responses must be a nonempty list")
            responses = [self._text(t, f"{identifier}.response") for t in responses]
            for trigger in triggers:
                if trigger in trigger_owners:
                    raise ValueError(f"Duplicate trigger {trigger!r} across categories")
                trigger_owners[trigger] = identifier
            self.categories.append((identifier, triggers, responses))

    @staticmethod
    def _text(value, label):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label} must be a nonempty string")
        return value.strip()

    @classmethod
    def _phrases(cls, values, label):
        if not isinstance(values, list) or not values:
            raise ValueError(f"{label} must be a nonempty list")
        phrases = [normalize(cls._text(v, label)) for v in values]
        if any(not p for p in phrases) or len(set(phrases)) != len(phrases):
            raise ValueError(f"{label} contains empty or duplicate normalized triggers")
        return phrases

    @classmethod
    def load(cls, path, rng=None):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")), rng)

    def choose(self, text):
        text = normalize(text)
        if any(contains(text, trigger) for trigger in self.identity_triggers):
            return Response("identity", None, self.identity)
        matches = [c for c in self.categories if any(contains(text, t) for t in c[1])]
        if not matches:
            return Response("fallback", None, self.fallback)
        identifier, _, responses = self.rng.choice(matches)
        return Response("category", identifier, self.rng.choice(responses))
