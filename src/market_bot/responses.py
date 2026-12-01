"""Whole-phrase routing with shared lessons and usage-weighted random answers."""

import hashlib
import json
import logging
import os
import random
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger(__name__)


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
    lesson_id: str | None = None


class ResponseBank:
    def __init__(self, data, rng=None, history_path=None, wake_phrase="Hello Market Bot"):
        if not isinstance(data, dict):
            raise ValueError("Response data must be an object")
        self.rng = rng if rng is not None else random.Random()
        self.history_path = Path(history_path) if history_path is not None else None
        self.identity = self._text(data.get("identity_response"), "identity_response")
        aliases = data.get("identity_triggers", ["who are you"])
        self.identity_triggers = self._phrases(aliases, "identity_triggers")
        self.fallback = self._text(data.get("fallback_response"), "fallback_response")
        categories = data.get("categories")
        if not isinstance(categories, list) or not categories:
            raise ValueError("categories must be a nonempty list")
        self.lessons = {}
        indexed = "lessons" in data
        if indexed:
            lessons = data["lessons"]
            if not isinstance(lessons, list) or not lessons:
                raise ValueError("lessons must be a nonempty list")
            for lesson in lessons:
                if not isinstance(lesson, dict):
                    raise ValueError("Each lesson must be an object")
                identifier = self._text(lesson.get("id"), "lesson id")
                if identifier in self.lessons:
                    raise ValueError(f"Duplicate lesson ID: {identifier}")
                value = self._text(lesson.get("value"), f"{identifier}.value")
                keys = lesson.get("keys")
                if not isinstance(keys, list) or not keys:
                    raise ValueError(f"{identifier}.keys must be a nonempty list")
                keys = [self._text(key, f"{identifier}.key") for key in keys]
                if len(set(keys)) != len(keys):
                    raise ValueError(f"{identifier}.keys contains duplicates")
                self.lessons[identifier] = {"value": value, "keys": keys}
        self.categories = []
        self._response_ids = {}
        self._response_texts = {}
        self._spoken_counts = {}
        ids, trigger_owners = set(), {}
        for category in categories:
            if not isinstance(category, dict):
                raise ValueError("Each category must be an object")
            identifier = self._text(category.get("id"), "category id")
            if identifier in ids:
                raise ValueError(f"Duplicate category ID: {identifier}")
            ids.add(identifier)
            triggers = self._phrases(category.get("triggers"), f"{identifier}.triggers")
            if indexed:
                if "responses" in category:
                    raise ValueError("Use lesson values and keys instead of category responses")
                response_ids = [
                    key for key, lesson in self.lessons.items() if identifier in lesson["keys"]
                ]
                if not response_ids:
                    raise ValueError(f"{identifier} has no lessons")
                responses = [self.lessons[key]["value"] for key in response_ids]
            else:
                responses = category.get("responses")
                if not isinstance(responses, list) or not responses:
                    raise ValueError(f"{identifier}.responses must be a nonempty list")
                # Duplicate text must not acquire extra probability or separate history.
                responses = list(
                    dict.fromkeys(self._text(t, f"{identifier}.response") for t in responses)
                )
                response_ids = ["text:" + hashlib.sha256(t.encode()).hexdigest() for t in responses]
            for trigger in triggers:
                if trigger in trigger_owners:
                    raise ValueError(f"Duplicate trigger {trigger!r} across categories")
                trigger_owners[trigger] = identifier
            self.categories.append((identifier, triggers, responses))
            self._response_ids[identifier] = response_ids
            self._response_texts[identifier] = dict(zip(response_ids, responses, strict=True))
            self._spoken_counts[identifier] = dict.fromkeys(response_ids, 0)
        for identifier, lesson in self.lessons.items():
            if unknown := set(lesson["keys"]) - ids:
                raise ValueError(f"{identifier} refers to unknown buckets: {sorted(unknown)}")
        # Keep the spoken guide in sync with editable buckets and the configured wake phrase.
        names = [identifier.replace("_", " ") for identifier, _, _ in self.categories]
        groups = [", ".join(names[start : start + 5]) for start in range(0, len(names), 5)]
        categories_text = (
            ". ".join(
                ("My topics are " if index == 0 else "You can also ask about ") + group
                for index, group in enumerate(groups)
            )
            + "."
        )
        self.identity = self.identity.replace("{wake_phrase}", wake_phrase).replace(
            "{categories}", categories_text
        )
        self._load_history()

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
    def load(cls, path, rng=None, history_path=None, wake_phrase="Hello Market Bot"):
        return cls(
            json.loads(Path(path).read_text(encoding="utf-8")), rng, history_path, wake_phrase
        )

    def _load_history(self):
        if self.history_path is None or not self.history_path.exists():
            return
        try:
            saved = json.loads(self.history_path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or saved.get("version") != 1:
                raise ValueError("Unsupported response history")
            buckets = saved.get("buckets")
            if not isinstance(buckets, dict):
                raise ValueError("Invalid response history buckets")
            # Ignore deleted IDs/buckets; new lessons start with full weight.
            loaded = {}
            for bucket, counts in self._spoken_counts.items():
                previous = buckets.get(bucket, {})
                if not isinstance(previous, dict):
                    raise ValueError("Invalid response history counts")
                loaded[bucket] = {}
                for key in counts:
                    count = previous.get(key, 0)
                    if type(count) is not int or count < 0:
                        raise ValueError("History counts must be nonnegative integers")
                    loaded[bucket][key] = count
                self._rebase(loaded[bucket])
            self._spoken_counts = loaded
        except (OSError, ValueError, TypeError) as error:
            LOG.warning("Ignoring unreadable response history: %s", error)

    @staticmethod
    def _rebase(counts):
        minimum = min(counts.values())
        if minimum:
            for key in counts:
                counts[key] -= minimum

    def _save_history(self):
        if self.history_path is None:
            return
        temporary = None
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.history_path.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump({"version": 1, "buckets": self._spoken_counts}, stream)
            os.replace(temporary, self.history_path)
        except OSError as error:
            # Keep the in-memory history and allow voice operation to continue.
            LOG.warning("Could not save response history: %s", error)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    LOG.warning("Could not remove temporary response history file")

    def mark_spoken(self, response):
        """Record only completed playback; shared lessons update every member bucket."""
        if response.kind != "category":
            return
        bucket = response.category_id
        if bucket not in self._response_ids or response.lesson_id not in self._response_ids[bucket]:
            raise ValueError("Response does not belong to this response bank")
        if self._response_texts[bucket][response.lesson_id] != response.text:
            raise ValueError("Response text does not match its lesson")
        for counts in self._spoken_counts.values():
            if response.lesson_id in counts:
                counts[response.lesson_id] += 1
                self._rebase(counts)
        self._save_history()

    def choose(self, text):
        text = normalize(text)
        if text == "who you" or any(
            text == trigger if trigger == "help" else contains(text, trigger)
            for trigger in self.identity_triggers
        ):
            return Response("identity", None, self.identity)
        # A short alias inside a longer topic is not a second topic: "price strategy"
        # means pricing. Separate mentions ("pricing and strategy") still both count.
        padded = " " + text + " "
        hits = [
            (category, match.start(), match.start() + len(trigger))
            for category in self.categories
            for trigger in category[1]
            for match in re.finditer(r"(?<= )" + re.escape(trigger) + r"(?= )", padded)
        ]
        owners = {
            category[0]
            for category, start, end in hits
            if not any(
                other_start <= start and end <= other_end and other_end - other_start > end - start
                for _, other_start, other_end in hits
            )
        }
        matches = [category for category in self.categories if category[0] in owners]
        if not matches:
            return Response("fallback", None, self.fallback)
        identifier, _, responses = self.rng.choice(matches)
        lesson_ids = self._response_ids[identifier]
        counts = self._spoken_counts[identifier]
        weights = [1.0 / (1 + counts[key]) ** 2 for key in lesson_ids]
        index = self.rng.choices(range(len(responses)), weights=weights, k=1)[0]
        return Response("category", identifier, responses[index], lesson_ids[index])

    def recognition_phrases(self):
        """Use the same editable topic vocabulary for recognition and answer routing."""
        return sorted(
            set(self.identity_triggers)
            | {"who you"}
            | {trigger for _, triggers, _ in self.categories for trigger in triggers}
        )
