import json
from pathlib import Path

import pytest

from scripts.setup_motion import update_config


def test_migration_preserves_calibration_audio_and_makes_an_exact_backup(tmp_path):
    data = json.loads(
        (Path(__file__).resolve().parents[1] / "config/robot.example.json").read_text()
    )
    data["audio"]["pcm_volume"] = 55
    data["audio"]["microphone_channel"] = 0
    data["servos"]["head"].update(inverted=True, min_us=900, max_us=2100, neutral=95)
    for joint in data["servos"].values():
        joint.update(max_speed=100, max_acceleration=600)
    for name in ("left_arm", "right_arm"):
        data["servos"][name].update(min_angle=30, max_angle=150, talk_amplitude=18)
    path = tmp_path / "robot.json"
    original = json.dumps(data).encode()
    path.write_bytes(original)
    backup_dir = tmp_path / "backup"
    backup = update_config(path, backup_dir)
    assert backup.read_bytes() == original
    updated = json.loads(path.read_text())
    for name, joint in updated["servos"].items():
        assert joint["max_speed"] == (400 if name == "head" else 150)
        assert joint["max_acceleration"] == (20000 if name == "head" else 7500)
        joint["max_speed"] = 100
        joint["max_acceleration"] = 600
        if name in ("left_arm", "right_arm"):
            assert (joint["min_angle"], joint["max_angle"], joint["talk_amplitude"]) == (
                45,
                135,
                45,
            )
            joint.update(min_angle=30, max_angle=150, talk_amplitude=18)
    assert updated == data
    current = path.read_bytes()
    assert update_config(path, backup_dir) is None
    assert path.read_bytes() == current
    assert len(list(backup_dir.glob("*.json"))) == 1


def test_invalid_config_is_not_replaced_or_backed_up(tmp_path):
    path = tmp_path / "robot.json"
    path.write_text('{"wake_prhase": "bad"}')
    before = path.read_bytes()
    with pytest.raises(ValueError):
        update_config(path, tmp_path / "backup")
    assert path.read_bytes() == before
    assert not (tmp_path / "backup").exists()


@pytest.mark.parametrize("limits,neutral", [((30, 150), 90), ((70, 125), 90), ((30, 150), 140)])
def test_full_speaking_range_preserves_existing_limits_and_audio(tmp_path, limits, neutral):
    from market_bot.config import load_config

    data = json.loads(
        (Path(__file__).resolve().parents[1] / "config/robot.example.json").read_text()
    )
    for name in ("left_arm", "right_arm"):
        data["servos"][name].update(
            min_angle=limits[0], max_angle=limits[1], neutral=neutral, talk_amplitude=14
        )
    path = tmp_path / "robot.json"
    path.write_text(json.dumps(data))
    update_config(path, tmp_path / "backup", full_speaking_range=True)
    updated = load_config(path)
    assert json.loads(path.read_text())["audio"] == data["audio"]
    for name in ("left_arm", "right_arm"):
        spec = updated.servos[name]
        assert (spec.min_angle, spec.max_angle, spec.neutral) == (*limits, neutral)
        assert spec.clamp(neutral - spec.talk_amplitude) == limits[0]
        assert spec.clamp(neutral + spec.talk_amplitude) == limits[1]


def test_arm_range_update_preserves_narrower_calibrated_limits(tmp_path):
    data = json.loads(
        (Path(__file__).resolve().parents[1] / "config/robot.example.json").read_text()
    )
    data["servos"]["left_arm"].update(min_angle=70, max_angle=125, talk_amplitude=18)
    data["servos"]["right_arm"].update(min_angle=80, max_angle=130, inverted=True)
    path = tmp_path / "robot.json"
    path.write_text(json.dumps(data))
    update_config(path, tmp_path / "backup")
    updated = json.loads(path.read_text())
    assert updated["servos"]["left_arm"]["min_angle"] == 70
    assert updated["servos"]["left_arm"]["max_angle"] == 125
    assert updated["servos"]["right_arm"]["min_angle"] == 80
    assert updated["servos"]["right_arm"]["max_angle"] == 130
    assert updated["servos"]["right_arm"]["inverted"]


def test_incompatible_arm_neutral_rejects_update_without_changing_original(tmp_path):
    data = json.loads(
        (Path(__file__).resolve().parents[1] / "config/robot.example.json").read_text()
    )
    data["servos"]["left_arm"].update(min_angle=30, max_angle=150, neutral=140)
    path = tmp_path / "robot.json"
    path.write_text(json.dumps(data))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        update_config(path, tmp_path / "backup")
    assert path.read_bytes() == before
    assert not (tmp_path / "backup").exists()
