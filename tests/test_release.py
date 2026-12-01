import hashlib
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scripts import apply_release as release

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def staged(tmp_path):
    stage, target = tmp_path / "stage", tmp_path / "target"
    files = release.REQUIRED | {
        path.relative_to(ROOT).as_posix() for path in (ROOT / "src/market_bot").glob("*.py")
    }
    for name in files:
        destination = stage / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / name).read_bytes())
    manifest = {
        "commit": "a" * 40,
        "files": {name: hashlib.sha256((stage / name).read_bytes()).hexdigest() for name in files},
    }
    (stage / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest))
    (target / "config").mkdir(parents=True)
    (target / "config/robot.json").write_bytes((ROOT / "config/robot.example.json").read_bytes())
    return stage, target, manifest


def test_full_release_preserves_settings_lessons_models_and_backs_up_old_code(staged):
    stage, target, manifest = staged
    for name, content in {
        "src/market_bot/app.py": b"broken old app",
        "src/market_bot/__pycache__/app.cpython-313.pyc": b"stale cache",
        "data/responses.json": b"edited lessons",
        "docs/Market_Bot_Lessons_and_Buckets.xlsx": b"edited workbook",
        "models/voice.onnx": b"existing model",
        ".cache/speech/answer.wav": b"existing cached speech",
    }.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    original_config = (target / "config/robot.json").read_bytes()
    release.verify_release(stage)
    backup = release.install_files(stage, target, manifest)
    assert (target / "config/robot.json").read_bytes() == original_config
    assert (target / "data/responses.json").read_bytes() == b"edited lessons"
    assert (target / "docs/Market_Bot_Lessons_and_Buckets.xlsx").read_bytes() == b"edited workbook"
    assert (target / "models/voice.onnx").read_bytes() == b"existing model"
    assert (target / ".cache/speech/answer.wav").read_bytes() == b"existing cached speech"
    assert (target / "src/market_bot/app.py").read_bytes() == (
        stage / "src/market_bot/app.py"
    ).read_bytes()
    assert not list((target / "src/market_bot").rglob("*.pyc"))
    with tarfile.open(backup) as archive:
        assert archive.extractfile("src/market_bot/app.py").read() == b"broken old app"
        assert archive.extractfile("config/robot.json").read() == original_config


def test_preflight_uses_complete_staged_source_despite_broken_installed_modules(staged):
    stage, target, _ = staged
    (target / "src/market_bot").mkdir(parents=True)
    (target / "src/market_bot/app.py").write_text("raise RuntimeError('old mixed modules')")
    release.preflight(stage, target, Path(sys.executable))
    (target / "config/robot.json").write_text('{"audio":{"length_scale":0}}')
    with pytest.raises(subprocess.CalledProcessError):
        release.preflight(stage, target, Path(sys.executable))


def test_release_checksums_and_required_modules_fail_before_install(staged):
    stage, target, manifest = staged
    (stage / "src/market_bot/app.py").write_text("corrupted transfer")
    with pytest.raises(ValueError, match="checksum"):
        release.verify_release(stage)
    assert not (target / ".cache").exists()
    del manifest["files"]["src/market_bot/app.py"]
    (stage / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Incomplete"):
        release.verify_release(stage)


@pytest.mark.parametrize("content", [b"", b"def broken(:"])
def test_empty_or_invalid_application_module_rejected_even_with_matching_hash(staged, content):
    stage, _, manifest = staged
    name = "src/market_bot/app.py"
    (stage / name).write_bytes(content)
    manifest["files"][name] = hashlib.sha256(content).hexdigest()
    (stage / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest))
    with pytest.raises((ValueError, SyntaxError)):
        release.verify_release(stage)


@pytest.mark.parametrize(
    "name",
    [
        "../outside.py",
        "/tmp/outside.py",
        "config/robot.json",
        ".venv/file",
        "models/voice",
        "C:/file",
    ],
)
def test_release_cannot_overwrite_local_assets_or_escape_target(tmp_path, name):
    with pytest.raises(ValueError):
        release.safe_path(tmp_path, name)
