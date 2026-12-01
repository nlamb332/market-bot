import json
import runpy
from pathlib import Path


def test_voice_migration_preserves_joint_audio_settings_and_original_backup(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts/setup_voice.py"
    upgrade = runpy.run_path(str(script))["upgrade_config"]
    path = tmp_path / "robot.json"
    original = {
        "wake_aliases": ["custom wake"],
        "audio": {"pcm_volume": 87, "microphone_channel": 0},
        "servos": {"head": {"channel": 0, "min_angle": 75, "max_angle": 125}},
    }
    path.write_text(json.dumps(original))
    upgraded = upgrade(path, tmp_path / "backup")
    assert upgraded["servos"] == original["servos"]
    assert upgraded["audio"]["pcm_volume"] == 87
    assert upgraded["audio"]["microphone_channel"] == 0
    assert upgraded["audio"]["tts_engine"] == "piper"
    assert upgraded["wake_aliases"] == [
        "custom wake",
        "hello market bought",
        "a market bot",
        "a market bought",
    ]
    backup = tmp_path / "backup/robot-before-voice-update.json"
    assert json.loads(backup.read_text()) == original
    upgrade(path, tmp_path / "backup")
    assert json.loads(backup.read_text()) == original
    assert json.loads(path.read_text()) == upgraded


def test_voice_migration_preserves_explicit_engine_and_casefolds_wake_alias(tmp_path):
    upgrade = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/setup_voice.py"))[
        "upgrade_config"
    ]
    path = tmp_path / "robot.json"
    path.write_text(
        json.dumps({"wake_aliases": ["HELLO MARKET BOUGHT"], "audio": {"tts_engine": "espeak"}})
    )
    result = upgrade(path, tmp_path / "backup")
    assert result["wake_aliases"] == ["HELLO MARKET BOUGHT", "a market bot", "a market bought"]
    assert result["audio"]["tts_engine"] == "espeak"


def test_precache_includes_rendered_identity_guide_and_each_lesson_once():
    from market_bot.responses import ResponseBank

    root = Path(__file__).resolve().parents[1]
    setup = runpy.run_path(str(root / "scripts/setup_voice.py"))
    bank = ResponseBank.load(root / "data/responses.json", wake_phrase="Hello Study Buddy")
    phrases = setup["precache_phrases"](bank)

    assert bank.identity in phrases
    assert "Hello Study Buddy" in phrases[phrases.index(bank.identity)]
    assert "{categories}" not in phrases[phrases.index(bank.identity)]
    expected = {bank.fallback}
    expected.update(text for _, _, answers in bank.categories for text in answers)
    assert set(phrases) == expected | {bank.identity}
    assert len(phrases) == len(set(phrases))


def test_kusal_switch_preserves_volume_cadence_and_other_settings(tmp_path):
    setup = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/setup_voice.py"))
    path = tmp_path / "robot.json"
    audio = {
        "tts_engine": "piper",
        "piper_model": "models/piper/en_US-lessac-medium.onnx",
        "pcm_volume": 100,
        "length_scale": 1.17,
        "sentence_silence": 0.28,
        "words_per_minute": 145,
        "microphone_channel": 0,
    }
    original = {"audio": audio, "servos": {"head": {"channel": 0}}}
    path.write_text(json.dumps(original))
    result = setup["upgrade_config"](path, tmp_path / "backup", voice="en_US-kusal-medium")
    assert result["audio"] == dict(audio, piper_model="models/piper/en_US-kusal-medium.onnx")
    assert result["servos"] == original["servos"]
    assert json.loads((tmp_path / "backup/robot-before-voice-update.json").read_text()) == original
    assert setup["upgrade_config"](path, tmp_path / "backup", voice="en_US-kusal-medium") == result
