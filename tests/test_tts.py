import sys
import wave
from dataclasses import replace
from types import SimpleNamespace

import pytest

from market_bot.config import AudioConfig
from market_bot.tts import SpeechCache, spoken_text, valid_wav


def fake_voice(tmp_path, monkeypatch):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"test model version one")
    (tmp_path / "voice.onnx.json").write_text("{}")
    calls = []

    class Voice:
        @staticmethod
        def load(path, use_cuda=False):
            calls.append(("load", path))
            return Voice()

        def synthesize(self, text, syn_config):
            calls.append(("synthesize", text, syn_config.length_scale))
            for value in (1, 2):
                yield SimpleNamespace(
                    sample_rate=16000,
                    sample_width=2,
                    sample_channels=1,
                    audio_int16_bytes=bytes((value, 0)) * 160,
                )

    monkeypatch.setitem(
        sys.modules,
        "piper",
        SimpleNamespace(
            PiperVoice=Voice, SynthesisConfig=lambda **kwargs: SimpleNamespace(**kwargs)
        ),
    )
    monkeypatch.setattr("market_bot.tts.importlib.metadata.version", lambda name: "1.8.0")
    config = AudioConfig(piper_model=str(model))
    cache = SpeechCache(config, tmp_path / "cache", tmp_path)
    return cache, calls


def test_sentence_pauses_and_cache_reuse_without_trailing_padding(tmp_path, monkeypatch):
    cache, calls = fake_voice(tmp_path, monkeypatch)
    path = cache.prepare("First sentence. Second sentence.")
    with wave.open(str(path), "rb") as wav:
        assert wav.getframerate() == 16000
        assert wav.getnframes() == 160 + 4000 + 160
        frames = wav.readframes(wav.getnframes())
        assert frames == b"\x01\x00" * 160 + b"\0" * 8000 + b"\x02\x00" * 160
    assert cache.prepare("First sentence. Second sentence.") == path
    assert [call[0] for call in calls] == ["load", "synthesize"]
    assert calls[-1][2] == pytest.approx(1.375)
    assert len(list(cache.cache_dir.iterdir())) == 1


def test_corrupt_wav_is_regenerated(tmp_path, monkeypatch):
    cache, calls = fake_voice(tmp_path, monkeypatch)
    path = cache.prepare("Test.")
    path.write_bytes(b"broken cached audio")
    assert cache.prepare("Test.") == path
    assert valid_wav(path)
    assert [c[0] for c in calls].count("synthesize") == 2


def test_truncated_cached_audio_is_regenerated(tmp_path, monkeypatch):
    cache, calls = fake_voice(tmp_path, monkeypatch)
    path = cache.prepare("Test.")
    path.write_bytes(path.read_bytes()[:-2])
    assert not valid_wav(path)
    assert cache.prepare("Test.") == path
    assert valid_wav(path)
    assert [c[0] for c in calls].count("synthesize") == 2


def test_model_and_delivery_changes_invalidate_old_audio(tmp_path, monkeypatch):
    cache, _ = fake_voice(tmp_path, monkeypatch)
    old = cache.prepare("A lesson.")
    cache.model_path.write_bytes(b"test model version two")
    replacement = SpeechCache(cache.config, cache.cache_dir, tmp_path)
    assert replacement.prepare("A lesson.") != old
    slower = SpeechCache(replace(cache.config, length_scale=1.2), cache.cache_dir, tmp_path)
    assert slower.prepare("A lesson.") != replacement.prepare("A lesson.")


def test_speech_rate_factor_invalidates_old_audio_and_does_not_compound(tmp_path, monkeypatch):
    cache, calls = fake_voice(tmp_path, monkeypatch)
    baseline = SpeechCache(replace(cache.config, speech_rate=1), cache.cache_dir, tmp_path)
    previous = baseline.prepare("A lesson.")
    slowed = cache.prepare("A lesson.")
    assert previous != slowed
    rates = [call[2] for call in calls if call[0] == "synthesize"]
    assert rates[1] == pytest.approx(rates[0] / 0.8)
    restarted = SpeechCache(cache.config, cache.cache_dir, tmp_path)
    assert restarted.prepare("A lesson.") == slowed
    assert [call[0] for call in calls].count("synthesize") == 2
    assert restarted.config.length_scale == 1.1
    assert restarted.config.pcm_volume == 100


def test_failed_synthesis_does_not_leave_partial_cache(tmp_path, monkeypatch):
    cache, _ = fake_voice(tmp_path, monkeypatch)

    def fail(*args):
        raise RuntimeError("synthesis failed")

    cache._piper = fail
    with pytest.raises(RuntimeError, match="synthesis failed"):
        cache.prepare("Test.")
    assert not list(cache.cache_dir.iterdir())


def test_missing_voice_has_actionable_error(tmp_path):
    cache = SpeechCache(AudioConfig(), tmp_path / "cache", tmp_path)
    with pytest.raises(RuntimeError, match="setup_voice.py"):
        cache.prepare("Test.")


def test_course_acronyms_are_expanded_for_speech_only():
    text = "Use ADPLAN and CLV. Evaluate MADE, TAM, SOM, and B2B."
    assert spoken_text(text) == (
        "Use ad plan and customer lifetime value. "
        "Evaluate made, total addressable market, serviceable obtainable market, "
        "and business to business."
    )
    assert spoken_text("A decision made today.") == "A decision made today."


def test_explicit_espeak_mode_remains_available_without_piper(tmp_path, monkeypatch):
    commands = []

    def generate(command, **kwargs):
        commands.append(command)
        with wave.open(command[command.index("-w") + 1], "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x01\x00" * 160)

    monkeypatch.setattr("market_bot.tts.subprocess.run", generate)
    cache = SpeechCache(AudioConfig(tts_engine="espeak"), tmp_path / "cache", tmp_path)
    assert valid_wav(cache.prepare("Test."))
    assert commands[0][0] == "espeak-ng"
    assert commands[0][commands[0].index("-s") + 1] == "120"
