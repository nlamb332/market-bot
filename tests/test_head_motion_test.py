import csv
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from market_bot.config import RobotConfig
from scripts import head_motion_test as head


@pytest.mark.parametrize("broken_application", [False, True])
def test_standalone_copy_runs_without_any_application_or_site_packages(
    tmp_path, broken_application
):
    project = tmp_path / "old-install"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    script = scripts / "head_motion_test.py"
    script.write_text(Path(head.__file__).read_text(encoding="utf-8"), encoding="utf-8")
    if broken_application:
        package = project / "src/market_bot"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "config.py").write_text('raise RuntimeError("Old app must not be imported")')
    config = project / "robot.json"
    config.write_text(
        json.dumps(
            {
                "servos": {
                    "head": {
                        "channel": 0,
                        "min_us": 900,
                        "max_us": 2100,
                        "min_angle": 70,
                        "max_angle": 125,
                        "neutral": 95,
                        "inverted": True,
                    }
                },
                "audio": {"old_version_field": True},
            }
        )
    )
    output = project / "logs"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(script),
            "--config",
            str(config),
            "--dry-run",
            "--case",
            "H90",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["version"] == 3 and manifest["simulated"] is True
    assert manifest["head"]["min_us"] == 900
    assert manifest["head"]["max_us"] == 2100
    assert manifest["head"]["inverted"] is True


@pytest.mark.parametrize(
    "change",
    [
        {"min_us": 2400, "max_us": 1000},
        {"neutral": 170},
        {"channel": True},
        {"inverted": "false"},
        {"max_speed": float("nan")},
    ],
)
def test_standalone_loader_rejects_invalid_head_settings(tmp_path, change):
    config = tmp_path / "robot.json"
    config.write_text(json.dumps({"servos": {"head": change}}))
    with pytest.raises(ValueError):
        head.load_config(config)


@pytest.mark.parametrize("kind", ["cosine", "minjerk"])
@pytest.mark.parametrize("start,end", [(75, 105), (135, 45), (90, 90)])
def test_motion_profiles_have_exact_endpoints_and_bounded_derivatives(kind, start, end):
    spec = RobotConfig().servos["head"]
    motion = head.Move(kind, start, end, 150, 600, spec)
    assert motion.sample(motion.duration) == end
    if start == end:
        assert motion.duration == 0
        return
    assert motion.sample(0) == start
    assert motion.peak_speed <= 150 + 1e-7
    assert motion.peak_accel <= 600 + 1e-7
    steps = 4000
    dt = motion.duration / steps
    positions = [motion.sample(step * dt) for step in range(steps + 1)]
    velocities = [(b - a) / dt for a, b in zip(positions, positions[1:], strict=False)]
    assert max(abs(value) for value in velocities) <= 150 + 1e-5
    assert (
        max(abs(b - a) / dt for a, b in zip(velocities, velocities[1:], strict=False)) <= 600 + 1e-3
    )
    assert all(min(start, end) <= value <= max(start, end) for value in positions)


def test_direct_and_linear_trials_do_not_claim_acceleration_limits():
    spec = RobotConfig().servos["head"]
    direct = head.Move("direct", 75, 105, 150, 600, spec)
    linear = head.Move("linear", 75, 105, 150, 600, spec)
    assert direct.duration == 0 and direct.sample(0) == 105
    assert direct.peak_speed is direct.peak_accel is None
    assert linear.duration == pytest.approx(0.2)
    assert linear.peak_accel is None
    assert linear.sample(0.1) == pytest.approx(90)


def test_idle_comparison_uses_same_path_and_limits_for_both_profiles():
    ramped, direct = head.build_trials("idle-compare")
    assert ramped.profile == "cosine" and direct.profile == "direct"
    assert ramped.angles == direct.angles == (75, 45, 75, 105, 135, 105, 75)
    assert ramped.hold == direct.hold is None
    assert all(abs(b - a) == 30 for a, b in zip(direct.angles, direct.angles[1:], strict=False))
    assert head.select_trials([ramped, direct], head.HeadCalibration(), ["IDLE-direct"])[0] == [
        direct
    ]


def test_direct_idle_emits_one_target_per_step_and_keeps_powered_holds(tmp_path):
    output = tmp_path / "direct-idle"
    assert (
        head.main(
            [
                "--dry-run",
                "--suite",
                "idle-compare",
                "--case",
                "IDLE-direct",
                "--hold",
                "5",
                "--cycles",
                "2",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    events = [json.loads(line) for line in (output / "events.jsonl").read_text().splitlines()]
    moves = [
        event
        for event in events
        if event["event"] == "MOVE_START" and event["phase"].startswith("C")
    ]
    assert [event["target"] for event in moves] == [45, 75, 105, 135, 105, 75] * 2
    assert all(
        event["profile"] == "direct"
        and event["planned_seconds"] == 0
        and event["speed_cap"] is None
        and event["accel_cap"] is None
        for event in moves
    )
    with (output / "commands.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    commands = [
        row for row in rows if row["phase"].startswith("C") and not row["phase"].endswith("_HOLD")
    ]
    assert len(commands) == 12
    holds = [row for row in rows if row["phase"].startswith("C") and row["phase"].endswith("_HOLD")]
    assert holds and all(row["pwm_enabled"] == "1" and row["pwm_write"] == "0" for row in holds)
    starts = {
        event["phase"]: event["elapsed_s"]
        for event in events
        if event["event"] == "HOLD_START" and event["phase"].startswith("C")
    }
    ends = {
        event["phase"]: event["elapsed_s"]
        for event in events
        if event["event"] == "HOLD_END" and event["phase"].startswith("C")
    }
    assert len(starts) == 12
    assert all(ends[phase] - start == pytest.approx(5) for phase, start in starts.items())


def test_calibrated_limits_reject_explicit_case_and_skip_unavailable_default_cases():
    from dataclasses import replace

    spec = replace(RobotConfig().servos["head"], min_angle=70, max_angle=125)
    selected, skipped = head.select_trials(head.build_trials("quick"), spec)
    assert "D90" in skipped and "IDLE" in skipped
    assert all(70 <= angle <= 125 for trial in selected for angle in trial.angles)
    with pytest.raises(ValueError, match="calibrated"):
        head.select_trials(head.build_trials("quick"), spec, ["IDLE"])
    with pytest.raises(ValueError, match="Unknown"):
        head.select_trials(head.build_trials("quick"), spec, ["typo"])
    assert not any(trial.release for trial in head.build_trials("quick"))
    assert head.build_trials("quick", include_release=True)[-1].release


def test_dry_run_logs_fixed_powered_holds_then_explicit_release_without_hardware(
    tmp_path, monkeypatch
):
    monkeypatch.setitem(sys.modules, "board", None)
    directory = tmp_path / "recording"
    assert (
        head.main(
            [
                "--dry-run",
                "--include-release",
                "--case",
                "P-cosine",
                "--case",
                "IDLE",
                "--case",
                "RELEASE",
                "--output",
                str(directory),
            ]
        )
        == 0
    )
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["simulated"] is True
    with (directory / "commands.csv").open(newline="") as stream:
        commands = list(csv.DictReader(stream))
    holds = [row for row in commands if row["phase"].endswith("_HOLD")]
    assert holds and all(row["pwm_write"] == "0" for row in holds)
    assert commands[-1]["pwm_enabled"] == "0"
    events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
    angles = [
        event["angle"]
        for event in events
        if event["event"] == "TARGET_COMMANDED"
        and event["trial"] == "IDLE"
        and event["phase"] != "SETUP_ALIGNMENT"
    ]
    assert angles == [75, 105, 135, 105, 75, 45]
    assert [event["event"] for event in events][-2:] == ["RUN_COMPLETE", "OUTPUT_OFF"]
    release_start = next(event for event in events if event["event"] == "RELEASE_START")
    assert events[-2]["elapsed_s"] - release_start["elapsed_s"] == pytest.approx(5)


def test_list_does_not_open_controller_or_create_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(head.HeadOutput, "open", lambda *_: pytest.fail("hardware opened"))
    path = tmp_path / "unused"
    assert head.main(["--list", "--output", str(path)]) == 0
    assert not path.exists()


def test_interrupt_releases_head_leaves_arms_off_and_closes_lock_and_bus(tmp_path, monkeypatch):
    channels = [SimpleNamespace(duty_cycle=0) for _ in range(16)]
    state = dict(bus_closed=False, lock_closed=False, pca_closed=False)
    bus = SimpleNamespace(deinit=lambda: state.update(bus_closed=True))
    pca = SimpleNamespace(channels=channels, deinit=lambda: state.update(pca_closed=True))
    monkeypatch.setitem(sys.modules, "board", SimpleNamespace(I2C=lambda: bus))
    monkeypatch.setitem(
        sys.modules, "adafruit_pca9685", SimpleNamespace(PCA9685=lambda *a, **k: pca)
    )
    monkeypatch.setattr(
        head,
        "ControllerLock",
        lambda: SimpleNamespace(acquire=lambda: None, close=lambda: state.update(lock_closed=True)),
    )

    def interrupt(trials, output, *_):
        output.command(105)
        assert channels[0].duty_cycle > 0
        assert all(channel.duty_cycle == 0 for channel in channels[1:])
        raise KeyboardInterrupt

    monkeypatch.setattr(head, "run_trials", interrupt)
    assert head.main(["--case", "H90", "--output", str(tmp_path / "interrupted")]) == 130
    assert all(channel.duty_cycle == 0 for channel in channels)
    assert all(state.values())
