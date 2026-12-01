import copy
import json
import random
import runpy
from collections import Counter
from pathlib import Path

import pytest

from market_bot.responses import Response, ResponseBank, normalize, wake_tail

DATA = Path(__file__).resolve().parents[1] / "data/responses.json"


def sample():
    return {
        "identity_response": "I am Market Bot.",
        "identity_triggers": ["who are you"],
        "fallback_response": "Choose a topic.",
        "categories": [
            {"id": "a", "triggers": ["price", "pricing"], "responses": ["A1", "A2"]},
            {"id": "b", "triggers": ["positioning"], "responses": ["B1"]},
        ],
    }


def test_wake_normalization_boundaries_and_same_utterance_tail():
    assert normalize("HELLO, Market Bot!") == "hello market bot"
    assert (
        wake_tail("Hello, Market Bot! Tell me about positioning.", ["Hello Market Bot"])
        == "tell me about positioning"
    )
    assert wake_tail("Hello Market Bot", ["Hello Market Bot"]) == ""
    assert wake_tail("Hello Market Botanical", ["Hello Market Bot"]) is None
    assert (
        wake_tail("hello market bought pricing", ["hello market bot", "hello market bought"])
        == "pricing"
    )


def test_whole_word_matching_and_identity_priority():
    bank = ResponseBank(sample(), random.Random(1))
    assert bank.choose("overpricing and repositioning").kind == "fallback"
    assert bank.choose("Who ARE you? Tell me about pricing").kind == "identity"
    assert bank.choose("Tell me about pricing").category_id == "a"


def test_each_conflicting_category_is_present_once_regardless_of_alias_count():
    class ChooseLast:
        def __init__(self):
            self.calls = []

        def choice(self, values):
            self.calls.append(values)
            return values[-1]

        def choices(self, values, weights, k):
            return [values[-1]]

    chooser = ChooseLast()
    response = ResponseBank(sample(), chooser).choose("price pricing price positioning")
    assert [c[0] for c in chooser.calls[0]] == ["a", "b"]
    assert response.category_id == "b"
    assert response.text == "B1"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["categories"].append(copy.deepcopy(d["categories"][0])),
        lambda d: d["categories"][0].update(responses=[]),
        lambda d: d["categories"][0].update(triggers=["!!!"]),
        lambda d: d["categories"][0].update(triggers=["PRICE", "price!"]),
        lambda d: d["categories"][1].update(triggers=["price"]),
        lambda d: d.update(identity_response=""),
        lambda d: d["categories"][0].update(responses=[42]),
    ],
)
def test_invalid_data_rejected(change):
    data = sample()
    change(data)
    with pytest.raises(ValueError):
        ResponseBank(data)


def test_reviewed_content_matches_workbook_and_has_fifteen_populated_buckets():
    bank = ResponseBank.load(DATA, random.Random(1))
    data = json.loads(DATA.read_text(encoding="utf-8"))
    root = DATA.parent.parent
    importer = runpy.run_path(str(root / "scripts/import_lessons.py"))
    workbook = root / data["source_document"]["path"]
    assert importer["build_catalog"](workbook, data) == data
    assert len(bank.categories) == 15
    assert len(bank.lessons) == 54
    assert [lesson["id"] for lesson in data["lessons"]] == [f"LL{i:03}" for i in range(1, 55)]
    assert all(len(answers) >= 3 for _, _, answers in bank.categories)
    assert not {"distribution", "ai", "incentives", "global_marketing"} & {
        c[0] for c in bank.categories
    }
    for identifier, _, answers in bank.categories:
        assert answers == [
            lesson["value"] for lesson in data["lessons"] if identifier in lesson["keys"]
        ]
        response = bank.choose(next(c[1][0] for c in bank.categories if c[0] == identifier))
        assert response.kind == "category"
    assert bank.choose("who are you").kind == "identity"
    response = bank.choose("Tell me something useful about strategy")
    assert response.category_id == "strategy"
    assert response.lesson_id in bank.lessons


def test_common_verb_made_does_not_accidentally_select_positioning():
    bank = ResponseBank.load(DATA, random.Random(7))
    assert bank.choose("How is pricing made?").category_id == "pricing"
    assert bank.choose("Tell me about the MADE framework").category_id == "positioning"


def test_recognition_vocabulary_comes_from_live_buckets_without_invented_corrections():
    bank = ResponseBank.load(DATA, random.Random(7))
    assert "positioning" in bank.recognition_phrases()
    assert "position" in bank.recognition_phrases()
    assert "who are you" in bank.recognition_phrases()
    assert bank.choose("tell me about position").category_id == "positioning"
    assert bank.choose("cynic").kind == "fallback"


@pytest.mark.parametrize(
    "question",
    [
        "Who are you?",
        "What are you?",
        "What do you do?",
        "What can you do?",
        "How do I use you?",
        "How can you help me?",
        "How do I use Market Bot?",
        "Tell me about yourself.",
        "Introduce yourself.",
        "What topics do you know?",
        "List your categories.",
        "What's your name?",
        "whats your name",
        "Help!",
    ],
)
def test_introduction_accepts_natural_questions_and_lists_every_live_category(question):
    bank = ResponseBank.load(DATA, wake_phrase="Hello Study Buddy")
    response = bank.choose(question)
    assert response.kind == "identity"
    assert "Hello Study Buddy" in response.text
    assert "Hello Market Bot" not in response.text
    assert "wait for my arm gesture" in response.text
    assert "ask again" in response.text
    assert "{" not in response.text
    for identifier, _, _ in bank.categories:
        assert identifier.replace("_", " ") in response.text


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("marketing", "marketing"),
        ("strategy", "strategy"),
        ("goals", "goals"),
        ("growth", "growth"),
        ("value", "value"),
        ("segmentation", "segmentation"),
        ("targeting", "targeting"),
        ("positioning", "positioning"),
        ("research", "research"),
        ("marketing math", "marketing_math"),
        ("pricing", "pricing"),
        ("branding", "branding"),
        ("advertising", "advertising"),
        ("customer experience", "customer_experience"),
        ("customer lifetime value", "customer_lifetime_value"),
        ("price strategy", "pricing"),
        ("value proposition", "positioning"),
        ("brand identity", "branding"),
        ("the MADE framework", "positioning"),
        ("ad plan", "advertising"),
    ],
)
def test_expected_topics_route_consistently_in_question_forms(question, expected):
    bank = ResponseBank.load(DATA)
    for prefix in ("", "Tell me about ", "Can you explain "):
        for _ in range(10):
            assert bank.choose(prefix + question).category_id == expected


def test_all_catalog_aliases_route_to_their_own_bucket():
    bank = ResponseBank.load(DATA)
    for identifier, triggers, _ in bank.categories:
        for trigger in triggers:
            assert bank.choose("tell me about " + trigger).category_id == identifier


def test_short_help_word_does_not_override_topic_question():
    bank = ResponseBank.load(DATA)
    assert bank.choose("Help me with pricing").category_id == "pricing"


def test_guide_regenerates_after_category_edit_without_changing_stored_template():
    data = sample()
    data["identity_response"] = "Say {wake_phrase}. {categories}"
    bank = ResponseBank(data)
    assert bank.identity == "Say Hello Market Bot. My topics are a, b."
    data["categories"].append({"id": "new_topic", "triggers": ["new topic"], "responses": ["New."]})
    assert "new topic" in ResponseBank(data).identity
    assert data["identity_response"] == "Say {wake_phrase}. {categories}"


class SelectIndex:
    def __init__(self):
        self.index = 0
        self.weights = []

    def choice(self, values):
        return values[0]

    def choices(self, values, weights, k):
        self.weights = weights
        return [values[self.index]]


def indexed():
    data = sample()
    data["lessons"] = [
        {"id": "shared", "value": "Shared lesson.", "keys": ["a", "b"]},
        {"id": "a2", "value": "Another A lesson.", "keys": ["a"]},
        {"id": "b2", "value": "Another B lesson.", "keys": ["b"]},
    ]
    for category in data["categories"]:
        del category["responses"]
    return data


def test_selected_but_unplayed_response_keeps_full_weight():
    rng = SelectIndex()
    bank = ResponseBank(sample(), rng)
    bank.choose("pricing")
    bank.choose("pricing")
    assert rng.weights == [1.0, 1.0]


def test_playback_reduces_weight_without_banning_repeats_and_recovers_after_peers():
    rng = SelectIndex()
    bank = ResponseBank(sample(), rng)
    first = bank.choose("pricing")
    bank.mark_spoken(first)
    bank.choose("pricing")
    assert rng.weights == [0.25, 1.0]
    bank.mark_spoken(first)
    bank.choose("pricing")
    assert rng.weights == pytest.approx([1 / 9, 1.0])
    rng.index = 1
    second = bank.choose("pricing")
    bank.mark_spoken(second)
    bank.choose("pricing")
    assert rng.weights == [0.25, 1.0]
    bank.mark_spoken(second)
    bank.choose("pricing")
    assert rng.weights == [1.0, 1.0]


def test_shared_lesson_is_downweighted_across_its_buckets():
    rng = SelectIndex()
    bank = ResponseBank(indexed(), rng)
    bank.mark_spoken(bank.choose("pricing"))
    bank.choose("positioning")
    assert rng.weights == [0.25, 1.0]
    assert bank.choose("pricing").lesson_id == "shared"


def test_random_sampling_favors_unheard_phrases_but_keeps_all_answers_possible():
    bank = ResponseBank(sample(), random.Random(27))
    first = bank.choose("pricing")
    bank.mark_spoken(first)
    results = Counter(bank.choose("pricing").text for _ in range(4000))
    assert 600 < results[first.text] < 1000  # About 20%, versus 50% before playback.
    assert len(results) == 2


def test_bucket_conflicts_stay_uniform_even_when_phrase_weights_change():
    bank = ResponseBank(sample(), random.Random(83))
    bank.mark_spoken(bank.choose("pricing"))
    results = Counter(bank.choose("pricing and positioning").category_id for _ in range(4000))
    assert 1800 < results["a"] < 2200
    assert 1800 < results["b"] < 2200


def test_history_survives_restart_and_updates_shared_bucket_counts(tmp_path):
    path = tmp_path / "nested" / "history.json"
    bank = ResponseBank(indexed(), SelectIndex(), path)
    bank.mark_spoken(bank.choose("pricing"))
    restarted_rng = SelectIndex()
    restarted = ResponseBank(indexed(), restarted_rng, path)
    restarted.choose("pricing")
    assert restarted_rng.weights == [0.25, 1.0]
    restarted.choose("positioning")
    assert restarted_rng.weights == [0.25, 1.0]
    assert len(list(path.parent.iterdir())) == 1  # No abandoned temporary writes.


@pytest.mark.parametrize(
    "history",
    [
        "not json",
        "[]",
        '{"version": 2}',
        '{"version": 1, "buckets": []}',
        '{"version": 1, "buckets": {"a": {"shared": -1}}}',
        '{"version": 1, "buckets": {"a": {"shared": true}}}',
    ],
)
def test_invalid_history_does_not_stop_voice_routing(tmp_path, history):
    path = tmp_path / "history.json"
    path.write_text(history)
    rng = SelectIndex()
    bank = ResponseBank(indexed(), rng, path)
    bank.choose("pricing")
    assert rng.weights == [1.0, 1.0]


def test_history_ignores_deleted_ids_and_starts_new_lessons_at_full_weight(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "buckets": {"a": {"shared": 1, "deleted": 9}, "deleted_bucket": {"gone": 2}},
            }
        )
    )
    rng = SelectIndex()
    bank = ResponseBank(indexed(), rng, path)
    bank.choose("pricing")
    assert rng.weights == [0.25, 1.0]
    assert "deleted" not in bank._spoken_counts["a"]


def test_failed_history_write_keeps_previous_file_and_in_memory_penalty(tmp_path, monkeypatch):
    path = tmp_path / "history.json"
    path.write_text('{"version": 1, "buckets": {}}')
    before = path.read_bytes()
    rng = SelectIndex()
    bank = ResponseBank(indexed(), rng, path)

    def fail(*args):
        raise OSError("simulated write failure")

    monkeypatch.setattr("market_bot.responses.os.replace", fail)
    bank.mark_spoken(bank.choose("pricing"))
    bank.choose("pricing")
    assert rng.weights == [0.25, 1.0]
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_identity_and_unknown_topics_do_not_change_lesson_history():
    bank = ResponseBank(indexed(), random.Random(5))
    before = copy.deepcopy(bank._spoken_counts)
    bank.mark_spoken(bank.choose("who are you"))
    bank.mark_spoken(bank.choose("unknown subject"))
    assert bank._spoken_counts == before
    with pytest.raises(ValueError):
        bank.mark_spoken(Response("category", "a", "Wrong text.", "shared"))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(lessons=[]),
        lambda d: d["lessons"].append(copy.deepcopy(d["lessons"][0])),
        lambda d: d["lessons"][0].update(keys=[]),
        lambda d: d["lessons"][0].update(keys=["a", "a"]),
        lambda d: d["lessons"][0].update(keys=["missing"]),
        lambda d: d["lessons"][0].update(value=""),
        lambda d: d["categories"][0].update(responses=["Ambiguous source"]),
        lambda d: d["categories"].append({"id": "unused", "triggers": ["unused"]}),
    ],
)
def test_invalid_indexed_content_is_rejected(change):
    data = indexed()
    change(data)
    with pytest.raises(ValueError):
        ResponseBank(data)


def test_identity_handles_exact_observed_dropped_are_without_matching_longer_sentences():
    bank = ResponseBank(sample())
    assert bank.choose("who you").kind == "identity"
    assert bank.choose("tell me who you spoke to").kind == "fallback"
    assert "who you" in bank.recognition_phrases()
