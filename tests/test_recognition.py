import json
import sys
import threading
from itertools import count
from types import SimpleNamespace

from market_bot.config import RobotConfig
from market_bot.recognition import Recognizer, build_grammars


def recognizer():
    instance = object.__new__(Recognizer)
    instance.config = RobotConfig()
    instance.decoder = SimpleNamespace(FinalResult=lambda: '{"text": "positioning"}')
    return instance


def test_wake_preserves_question_after_phrase_and_ignores_other_speech():
    rec = recognizer()
    results = iter([("tell me about pricing", None), ("hello market bot positioning", None)])
    rec._next = lambda: next(results)
    assert rec.wait_wake(threading.Event(), lambda: None) == "positioning"


def test_question_silence_times_out(monkeypatch):
    rec = recognizer()
    rec._next = lambda: (None, "")
    ticks = iter(range(30))
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.question(threading.Event(), lambda: None) is None


def test_long_question_returns_partial_at_duration_limit(monkeypatch):
    rec = recognizer()
    rec._next = lambda: (None, "positioning")
    ticks = iter(range(30))
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.question(threading.Event(), lambda: None) == "positioning"


def test_final_question_returned_immediately():
    rec = recognizer()
    rec._next = lambda: ("who are you", None)
    assert rec.question(threading.Event(), lambda: None) == "who are you"


def test_heard_bought_is_a_valid_wake_and_preserves_the_topic():
    rec = recognizer()
    rec._next = lambda: ("hello market bought tell me about positioning", None)
    assert rec.wait_wake(threading.Event(), lambda: None) == "tell me about positioning"


def test_observed_a_market_bought_uses_domain_grammar_and_preserves_question():
    config = RobotConfig()
    grammar = build_grammars(config, ["positioning", "pricing"])
    for wake in ("a market bought", "a market bot"):
        assert wake in grammar["wake"]
        assert wake + " tell me about positioning" in grammar["wake"]
        rec = recognizer()
        results = iter(
            [("the market bought some stock", None), (wake + " tell me about positioning", None)]
        )
        rec._next = lambda results=results: next(results)
        assert rec.wait_wake(threading.Event(), lambda: None) == "tell me about positioning"
    assert "tell me about positioning" in grammar["question"]
    assert "market bought" not in grammar["wake"]


def test_wake_split_across_adjacent_final_results_is_preserved(monkeypatch):
    rec = recognizer()
    results = iter([("hello", None), ("market bought tell me about positioning", None)])
    rec._next = lambda: next(results)
    ticks = iter([1.0, 2.0])
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.wait_wake(threading.Event(), lambda: None) == "tell me about positioning"


def test_every_wake_alias_split_boundary_preserves_the_following_question(monkeypatch):
    config = RobotConfig()
    clock = count(1.0, 0.5)
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(clock))
    for phrase in (config.wake_phrase, *config.wake_aliases):
        words = phrase.lower().split()
        for boundary in range(1, len(words)):
            rec = recognizer()
            results = iter(
                [
                    (" ".join(words[:boundary]), None),
                    (" ".join(words[boundary:]) + " pricing", None),
                ]
            )
            rec._next = lambda results=results: next(results)
            assert rec.wait_wake(threading.Event(), lambda: None) == "pricing"


def test_old_hello_cannot_wake_later_unrelated_speech(monkeypatch):
    rec = recognizer()
    results = iter(
        [("hello", None), ("market bought pricing", None), ("hello market bot positioning", None)]
    )
    rec._next = lambda: next(results)
    ticks = iter([1.0, 5.0, 6.0])
    monkeypatch.setattr("market_bot.recognition.time.monotonic", lambda: next(ticks))
    assert rec.wait_wake(threading.Event(), lambda: None) == "positioning"


def test_domain_grammars_include_wake_with_question_and_unknown_escape():
    grammars = build_grammars(RobotConfig(), ["positioning", "pricing", "who are you"])
    assert "hello market bot tell me about positioning" in grammars["wake"]
    assert "hello market bought tell me about positioning" in grammars["wake"]
    assert "tell me about pricing" in grammars["question"]
    assert "[unk]" in grammars["wake"] and "[unk]" in grammars["question"]
    assert "cynic" not in grammars["question"]


def test_introductions_and_each_category_have_question_and_combined_wake_coverage():
    from pathlib import Path

    from market_bot.responses import ResponseBank

    bank = ResponseBank.load(Path(__file__).resolve().parents[1] / "data/responses.json")
    grammars = build_grammars(RobotConfig(), bank.recognition_phrases())
    for question in bank.identity_triggers:
        assert question in grammars["question"]
        assert "hello market bot " + question in grammars["wake"]
    assert "tell me about who are you" not in grammars["question"]
    for identifier, _, _ in bank.categories:
        question = "tell me about " + identifier.replace("_", " ")
        assert question in grammars["question"]
        assert "hello market bought " + question in grammars["wake"]
        assert "teach me about " + identifier.replace("_", " ") in grammars["question"]
    assert "tell me about what do you do" not in grammars["question"]


def test_native_decoder_receives_domain_grammar_and_switches_phase(tmp_path, monkeypatch):
    model = tmp_path / RobotConfig().model_path / "am"
    model.mkdir(parents=True)
    (model / "final.mdl").write_bytes(b"mock")
    phases = []

    class Decoder:
        def __init__(self, model, rate, grammar):
            self.phrases = json.loads(grammar)
            self.resets = 0

        def Reset(self):
            self.resets += 1

    monkeypatch.setitem(
        sys.modules,
        "vosk",
        SimpleNamespace(
            Model=lambda path: SimpleNamespace(
                vosk_model_find_word=lambda word: -1 if word == "adplan" else 1
            ),
            KaldiRecognizer=Decoder,
            SetLogLevel=lambda level: None,
        ),
    )
    monkeypatch.setattr(
        "market_bot.recognition.Microphone",
        lambda config: SimpleNamespace(set_paused=lambda value: phases.append(value)),
    )
    rec = Recognizer(RobotConfig(), tmp_path, topic_phrases=["positioning", "ADPLAN", "ad plan"])
    assert "adplan" not in rec.grammars["question"]
    assert "ad plan" in rec.grammars["question"]
    assert "tell me about adplan" not in rec.grammars["question"]
    assert "hello market bot tell me about adplan" not in rec.grammars["wake"]
    assert "[unk]" in rec.grammars["question"] and "[unk]" in rec.grammars["wake"]
    rec.resume()
    wake_decoder = rec.decoder
    rec.pause()
    rec.resume("question")
    assert rec.decoder is not wake_decoder
    assert "tell me about positioning" in rec.decoder.phrases
    assert rec.decoder.resets == 1 and wake_decoder.resets == 1
    assert phases == [False, True, False]
