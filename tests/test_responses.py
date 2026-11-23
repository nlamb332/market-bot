import copy
import random
from pathlib import Path

import pytest

from market_bot.responses import ResponseBank, normalize, wake_tail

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


def test_example_content_is_loadable_and_has_multiple_answers():
    bank = ResponseBank.load(DATA, random.Random(1))
    assert len(bank.categories) == 6
    assert all(len(answers) >= 2 for _, _, answers in bank.categories)
    assert bank.choose("who are you").kind == "identity"
