import json
from dataclasses import replace
from pathlib import Path

import pytest

from market_bot.config import AudioConfig, RobotConfig, ServoConfig, load_config


def test_repository_example_loads():
    path = Path(__file__).resolve().parents[1] / "config/robot.example.json"
    config = load_config(path)
    assert [s.channel for s in config.servos.values()] == [0, 1, 2]
    assert config.wake_phrase == "Hello Market Bot"
    assert config.servos["head"].max_speed == 400
    assert config.servos["left_arm"].max_speed == config.servos["right_arm"].max_speed == 150
    for name in ("left_arm", "right_arm"):
        assert config.servos[name].min_angle == 45
        assert config.servos[name].max_angle == 135
        assert config.servos[name].talk_amplitude == 45


def test_missing_motor_rates_inherit_defaults_by_joint_without_changing_calibration(tmp_path):
    data = {
        "servos": {
            "head": {"channel": 0, "inverted": True, "min_us": 900},
            "left_arm": {"channel": 1},
            "right_arm": {"channel": 2, "max_speed": 75},
        }
    }
    path = tmp_path / "robot.json"
    path.write_text(json.dumps(data))
    config = load_config(path)
    assert config.servos["head"].max_speed == 400
    assert config.servos["head"].inverted and config.servos["head"].min_us == 900
    assert config.servos["left_arm"].max_speed == 150
    assert config.servos["right_arm"].max_speed == 75


@pytest.mark.parametrize(
    "changes",
    [
        {"channel": True},
        {"channel": 16},
        {"min_us": 2500, "max_us": 500},
        {"neutral": 170},
        {"min_angle": float("nan")},
        {"inverted": "false"},
        {"max_speed": 0},
        {"max_acceleration": float("nan")},
        {"max_acceleration": -1},
    ],
)
def test_servo_configuration_rejects_bad_values(changes):
    with pytest.raises(ValueError):
        replace(ServoConfig(0), **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"wake_angle": 170},
        {"wake_phrase": "!!!"},
        {"wake_aliases": ("!!!",)},
        {"oled_addresses": (0x3C, 0x3C)},
        {"question_timeout": float("inf")},
    ],
)
def test_robot_configuration_rejects_bad_values(changes):
    with pytest.raises(ValueError):
        replace(RobotConfig(), **changes)


def test_duplicate_channels_and_invalid_audio_rejected():
    with pytest.raises(ValueError):
        RobotConfig(servos={k: ServoConfig(0) for k in ("head", "left_arm", "right_arm")})
    with pytest.raises(ValueError):
        AudioConfig(capture_channels=1, microphone_channel=1)


def test_unknown_keys_rejected_instead_of_silently_ignored(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"wake_prhase": "hello"}))
    with pytest.raises(ValueError, match="Invalid robot configuration"):
        load_config(path)


@pytest.mark.parametrize(
    "change",
    [
        {"tts_engine": "unknown"},
        {"piper_model": ""},
        {"length_scale": float("nan")},
        {"sentence_silence": -1},
        {"length_scale": 0.1},
        {"speech_rate": float("nan")},
        {"speech_rate": 0},
    ],
)
def test_invalid_neural_voice_settings_are_rejected(change):
    with pytest.raises(ValueError):
        replace(AudioConfig(), **change)
