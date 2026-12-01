#!/usr/bin/env python3
"""Install a verified full release into an existing Pi project, retaining local settings."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

PRESERVE = {"data/responses.json", "docs/Market_Bot_Lessons_and_Buckets.xlsx"}
REQUIRED = {
    "src/market_bot/__main__.py",
    "src/market_bot/app.py",
    "src/market_bot/config.py",
    "src/market_bot/animation.py",
    "src/market_bot/motion.py",
    "src/market_bot/trajectory.py",
    "scripts/install_service.sh",
    "scripts/setup_recognition.py",
    "deploy/market-bot.service.in",
    "data/responses.json",
    "config/robot.example.json",
}


def safe_path(root, name):
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or ":" in name
        or path.is_absolute()
        or any(part in ("..", ".git", ".venv", "models", ".cache") for part in path.parts)
        or name == "config/robot.json"
    ):
        raise ValueError(f"Unexpected release path: {name!r}")
    destination = root.joinpath(*path.parts)
    if not destination.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes project: {name}")
    if destination.is_symlink():
        raise ValueError(f"Refusing to replace symlink: {name}")
    return destination


def verify_release(stage):
    manifest = json.loads((stage / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    files = manifest["files"]
    if not isinstance(files, dict) or not REQUIRED <= files.keys():
        raise ValueError("Incomplete release: required application modules are missing")
    for name, expected in files.items():
        path = safe_path(stage, name)
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError(f"Release checksum failed: {name}")
        if name.endswith(".py"):
            if not content.strip() and not name.endswith("/__init__.py"):
                raise ValueError(f"Empty Python module: {name}")
            compile(content, str(path), "exec")
    return manifest


def preflight(stage, target, python):
    # Explicit source path avoids importing the very installation being repaired.
    program = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from market_bot.app import main
from market_bot.config import load_config
from market_bot.responses import ResponseBank
assert callable(main) and callable(load_config)
target, stage = Path(sys.argv[2]), Path(sys.argv[3])
config = load_config(target / 'config/robot.json')
lessons = target / 'data/responses.json'
if not lessons.exists():
    lessons = stage / 'data/responses.json'
bank = ResponseBank.load(lessons, wake_phrase=config.wake_phrase)
print('Release imports/configuration/lessons: valid; categories:', len(bank.categories))
print('Retained voice:', config.audio.piper_model)
print('Retained volume/base cadence:', config.audio.pcm_volume, config.audio.length_scale)
print('Speech rate multiplier:', config.audio.speech_rate)
"""
    subprocess.run(
        [str(python), "-I", "-c", program, str(stage / "src"), str(target), str(stage)],
        check=True,
        cwd=target,
    )


def install_files(stage, target, manifest):
    """Back up before copying; return the durable backup even if a later check fails."""
    files = manifest["files"]
    selected = [name for name in files if name not in PRESERVE or not (target / name).exists()]
    for name in files:
        safe_path(target, name)
    cache = target / ".cache"
    if not cache.resolve().is_relative_to(target):
        raise ValueError("Backup directory escapes project")
    cache.mkdir(exist_ok=True)
    backup_dir = Path(tempfile.mkdtemp(prefix="release-backup-", dir=cache))
    backup = backup_dir / "previous.tar.gz"
    with tarfile.open(backup, "w:gz") as archive:
        for name in sorted(set(selected) | PRESERVE | {"config/robot.json"}):
            source = target / name
            if source.is_file():
                archive.add(source, arcname=name, recursive=False)
    (backup_dir / "install.json").write_text(
        json.dumps(
            {
                "release": manifest["commit"],
                "installed_at": datetime.now(timezone.utc).isoformat(),
                "new_files": [name for name in selected if not (target / name).exists()],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Previous files and configuration backed up to {backup}", flush=True)
    for name in selected:
        destination = safe_path(target, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=destination.parent, prefix=".release-")
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write((stage / name).read_bytes())
            os.chmod(temporary, 0o755 if name.endswith(".sh") else 0o644)
            os.replace(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
    # Remove only compiled caches inside the replaced application package.
    package = target / "src/market_bot"
    for path in package.rglob("*.pyc"):
        if path.resolve().is_relative_to(package.resolve()) and not path.is_symlink():
            path.unlink()
    (target / "RELEASE_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return backup


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, required=True)
    args = parser.parse_args(argv)
    stage = Path(__file__).resolve().parents[1]
    target = args.target.resolve()
    if stage == target or stage.is_relative_to(target) or target.is_relative_to(stage):
        raise ValueError("Extract the release separately from the existing project")
    python = target / ".venv/bin/python"
    if not python.is_file() or not (target / "config/robot.json").is_file():
        raise ValueError("Target must contain your existing .venv and config/robot.json")
    manifest = verify_release(stage)
    for name in manifest["files"]:
        safe_path(target, name)
    preflight(stage, target, python)
    env = {**os.environ, "PYTHONPATH": str(target / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(["sudo", "systemctl", "stop", "market-bot"], check=True)
    try:
        install_files(stage, target, manifest)
        subprocess.run(
            [str(python), "scripts/setup_recognition.py"], cwd=target, env=env, check=True
        )
        subprocess.run(["sudo", "systemctl", "reset-failed", "market-bot"], check=True)
        subprocess.run(["bash", "scripts/install_service.sh"], cwd=target, env=env, check=True)
    except Exception:
        print(
            "Installation/check failed. See the error above and .cache/release-backup-*/. "
            "No voice/model download was attempted. Service was stopped before replacing code.",
            file=sys.stderr,
        )
        raise
    print(f"Installed full release {manifest['commit']}; boot service enabled.")
    print("Calibration, voice, volume, base cadence, models and edited lessons retained.")
    print("Speech uses the configured rate factor (default 0.8); cached audio refreshes on use.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Release installation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
