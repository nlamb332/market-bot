import json

from scripts.setup_recognition import update_config


def test_wake_migration_preserves_audio_joints_custom_aliases_and_backup(tmp_path):
    path = tmp_path / "robot.json"
    original = {
        "wake_aliases": ["HELLO MARKET BOUGHT", "custom wake"],
        "audio": {
            "piper_model": "models/piper/en_US-kusal-medium.onnx",
            "pcm_volume": 100,
            "length_scale": 1.17,
        },
        "servos": {
            "head": {"channel": 0, "neutral": 95},
            "left_arm": {"channel": 1},
            "right_arm": {"channel": 2},
        },
    }
    payload = json.dumps(original).encode()
    path.write_bytes(payload)
    backup = update_config(path, tmp_path / "backups")
    assert backup.read_bytes() == payload
    updated = json.loads(path.read_text())
    assert updated == dict(
        original,
        wake_aliases=["HELLO MARKET BOUGHT", "custom wake", "a market bot", "a market bought"],
    )
    assert update_config(path, tmp_path / "backups") is None
    assert len(list((tmp_path / "backups").iterdir())) == 1


def test_wake_migration_keeps_custom_wake_phrase(tmp_path):
    path = tmp_path / "robot.json"
    path.write_text(json.dumps({"wake_phrase": "Hello Study Buddy", "wake_aliases": []}))
    before = path.read_bytes()
    assert update_config(path, tmp_path / "backups") is None
    assert path.read_bytes() == before
