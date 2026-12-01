#!/usr/bin/env python3
"""Film labeled head-only motion trials; save commanded PWM and event logs."""

import argparse
import csv
import json
import math
import signal
import sys
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_bot.config import load_config  # noqa: E402
from market_bot.ownership import ControllerLock  # noqa: E402
from market_bot.trajectory import TravelProfile  # noqa: E402


@dataclass(frozen=True)
class Trial:
    id: str
    label: str
    angles: tuple[float, ...]
    profile: str = "cosine"
    speed: float = 150
    accel: float = 1500
    hold: float | None = None
    release: bool = False


class Move:
    """Command trajectories, including their attainable peaks for short moves."""

    def __init__(self, kind, start, end, speed, accel, spec):
        self.kind, self.start, self.end = kind, start, end
        self.distance = abs(end - start)
        self.native = None
        self.duration = self.peak_speed = self.peak_accel = 0.0
        if not self.distance:
            return
        if kind == "direct":
            self.peak_speed = self.peak_accel = None
        elif kind == "linear":
            self.duration = self.distance / speed
            self.peak_speed, self.peak_accel = speed, None
        elif kind == "cosine":
            self.native = TravelProfile(
                start, end, replace(spec, max_speed=speed, max_acceleration=accel)
            )
            self.duration, self.peak_speed = self.native.duration, self.native.speed
            self.peak_accel = math.pi * self.native.speed / (2 * self.native.ramp)
        elif kind == "minjerk":
            self.duration = max(
                1.875 * self.distance / speed, math.sqrt(10 / math.sqrt(3) * self.distance / accel)
            )
            self.peak_speed = 1.875 * self.distance / self.duration
            self.peak_accel = 10 / math.sqrt(3) * self.distance / self.duration**2
        else:
            raise ValueError(f"Unknown motion profile: {kind}")

    def sample(self, elapsed):
        if self.duration == 0 or elapsed >= self.duration:
            return self.end
        u = max(0, elapsed / self.duration)
        if self.native is not None:
            return self.native.sample(elapsed)[0]
        fraction = u if self.kind == "linear" else 10 * u**3 - 15 * u**4 + 6 * u**5
        return self.start + (self.end - self.start) * fraction


def build_trials(
    suite, start=75, end=105, speed=150, accel=1500, profile="cosine", include_release=False
):
    if suite == "custom":
        trials = [
            Trial("CUSTOM", "Custom out and back", (start, end, start), profile, speed, accel)
        ]
    else:
        holds = (90, 75, 105) if suite == "quick" else (90, 75, 105, 60, 120, 45, 135)
        trials = [
            Trial(f"H{angle}", f"Static powered hold at {angle} degrees", (angle,), hold=8)
            for angle in holds
        ]
        trials.extend(
            Trial(f"P-{kind}", f"Profile: {kind}", (75, 105, 75), kind)
            for kind in ("direct", "linear", "cosine", "minjerk")
        )
        distances = (10, 90) if suite == "quick" else (10, 30, 60, 90)
        trials.extend(
            Trial(
                f"D{distance}",
                f"Distance: {distance} degrees",
                (90 - distance / 2, 90 + distance / 2, 90 - distance / 2),
            )
            for distance in distances
        )
        speeds = (60, 150, 400) if suite == "quick" else (60, 90, 150, 400)
        trials.extend(
            Trial(f"S{value}", f"Speed cap: {value} deg/s", (75, 105, 75), speed=value, accel=20000)
            for value in speeds
        )
        accelerations = (600, 7500) if suite == "quick" else (600, 1500, 7500, 20000)
        trials.extend(
            Trial(
                f"A{value}", f"Acceleration cap: {value} deg/s squared", (75, 105, 75), accel=value
            )
            for value in accelerations
        )
        trials.append(
            Trial(
                "IDLE",
                "Current idle head sequence, head alone",
                (45, 75, 105, 135, 105, 75, 45),
                speed=90,
                accel=600,
            )
        )
    if include_release:
        trials.append(
            Trial(
                "RELEASE",
                "Powered hold then PWM OFF; support the head",
                (90,),
                hold=8,
                release=True,
            )
        )
    return trials


def select_trials(trials, spec, ids=()):
    selected, skipped = [], []
    unknown = set(ids) - {trial.id for trial in trials}
    if unknown:
        raise ValueError("Unknown case IDs: " + ", ".join(sorted(unknown)))
    for trial in trials:
        if ids and trial.id not in ids:
            continue
        if not all(spec.min_angle <= angle <= spec.max_angle for angle in trial.angles):
            if ids or trial.id == "CUSTOM":
                raise ValueError(
                    f"{trial.id} exceeds the calibrated {spec.min_angle:g}..{spec.max_angle:g} degree limits"
                )
            skipped.append(trial.id)
        else:
            selected.append(trial)
    if not selected:
        raise ValueError("No selected trials fit the calibrated head limits")
    return selected, skipped


class Clock:
    def __init__(self, simulated=False):
        self.simulated, self.virtual = simulated, 0.0
        self.origin = time.monotonic()

    def now(self):
        return self.virtual if self.simulated else time.monotonic() - self.origin

    def sleep(self, seconds):
        if self.simulated:
            self.virtual += seconds
        else:
            time.sleep(seconds)


class HeadOutput:
    """One controller instance; only the configured head channel is enabled."""

    def __init__(self, config, simulated=False):
        self.config, self.spec, self.simulated = config, config.servos["head"], simulated
        self.bus = self.pca = None
        self.lock = ControllerLock()
        self.tick_us = 1_000_000 / (4096 * 50)
        self.last_count = None

    def open(self):
        if self.simulated:
            return
        self.lock.acquire()
        try:
            import board
            from adafruit_pca9685 import PCA9685

            self.bus = board.I2C()
            self.pca = PCA9685(self.bus, address=self.config.pca_address)
            self.pca.frequency = 50
            for channel in self.pca.channels:
                channel.duty_cycle = 0
        except BaseException:
            self.close()
            raise

    def command(self, angle):
        if not math.isfinite(angle) or not self.spec.min_angle <= angle <= self.spec.max_angle:
            raise ValueError("Requested head angle is outside calibrated limits")
        count = round(self.spec.pulse_us(angle) / self.tick_us)
        changed = count != self.last_count
        if changed:
            if self.pca is not None:
                self.pca.channels[self.spec.channel].duty_cycle = count << 4
            self.last_count = count
        return count, count * self.tick_us, changed

    def release(self):
        if self.pca is not None:
            self.pca.channels[self.spec.channel].duty_cycle = 0
        self.last_count = None

    def close(self):
        try:
            try:
                self.release()
            finally:
                if self.pca is not None:
                    self.pca.deinit()
                    self.pca = None
        finally:
            try:
                if self.bus is not None:
                    self.bus.deinit()
                    self.bus = None
            finally:
                self.lock.close()


class Recorder:
    def __init__(self, directory, clock):
        self.clock = clock
        self.events = (directory / "events.jsonl").open("w", encoding="utf-8")
        self.commands_file = (directory / "commands.csv").open("w", newline="", encoding="utf-8")
        self.commands = csv.writer(self.commands_file)
        self.commands.writerow(
            (
                "elapsed_s",
                "trial",
                "phase",
                "command_deg",
                "pca_count",
                "pulse_us",
                "pwm_write",
                "pwm_enabled",
            )
        )

    def event(self, event, **details):
        item = dict(elapsed_s=round(self.clock.now(), 4), event=event, **details)
        self.events.write(json.dumps(item, allow_nan=False) + "\n")
        self.events.flush()
        print(f"[t={self.clock.now():7.2f}s] {event}: " + json.dumps(details), flush=True)

    def command(self, trial, phase, angle, output):
        count, pulse, changed = output.command(angle)
        self.commands.writerow(
            (
                f"{self.clock.now():.4f}",
                trial,
                phase,
                f"{angle:.5f}",
                count,
                f"{pulse:.3f}",
                int(changed),
                1,
            )
        )

    def released(self, trial):
        self.commands.writerow((f"{self.clock.now():.4f}", trial, "PWM_OFF", "", "", "", 1, 0))

    def close(self):
        self.events.close()
        self.commands_file.close()


def hold(angle, seconds, trial, phase, output, recorder, clock):
    recorder.event(
        "HOLD_START", trial=trial, phase=phase, angle=angle, seconds=seconds, pwm="ON; fixed target"
    )
    remaining = seconds
    while remaining > 1e-8:
        recorder.command(trial, phase, angle, output)
        delay = min(0.2, remaining)
        clock.sleep(delay)
        remaining -= delay
    recorder.event("HOLD_END", trial=trial, phase=phase)


def move(start, end, trial, phase, profile, speed, accel, output, recorder, clock):
    plan = Move(profile, start, end, speed, accel, output.spec)
    recorder.event(
        "MOVE_START",
        trial=trial,
        phase=phase,
        start=start,
        target=end,
        distance=abs(end - start),
        profile=profile,
        speed_cap=speed if profile != "direct" else None,
        accel_cap=accel if profile in ("cosine", "minjerk") else None,
        planned_seconds=round(plan.duration, 5),
        planned_peak_speed=plan.peak_speed,
        planned_peak_accel=plan.peak_accel,
    )
    if plan.duration == 0:
        recorder.command(trial, phase, end, output)
    else:
        steps = max(1, math.ceil(plan.duration * 50))
        dt = plan.duration / steps
        for step in range(1, steps + 1):
            clock.sleep(dt)
            elapsed = plan.duration if step == steps else step * dt
            recorder.command(trial, phase, plan.sample(elapsed), output)
    recorder.event("TARGET_COMMANDED", trial=trial, phase=phase, angle=end)


def run_trials(
    trials, output, recorder, clock, hold_seconds=3, cycles=1, countdown=3, interactive=False
):
    position = output.spec.neutral
    recorder.event(
        "INITIAL_POSITION",
        angle=position,
        note="Assumed neutral, no position sensor; first positioning can move quickly",
    )
    recorder.command("SETUP", "INITIAL_POSITION", position, output)
    hold(position, 3, "SETUP", "INITIAL_HOLD", output, recorder, clock)
    for number, trial in enumerate(trials, 1):
        print(
            f"\n{'=' * 64}\nTRIAL {number}/{len(trials)}: {trial.id} | {trial.label}\n{'=' * 64}",
            flush=True,
        )
        if interactive:
            input("Start this clip, then press Enter for the countdown: ")
        recorder.event(
            "TRIAL_PREPARE",
            trial=trial.id,
            **{key: value for key, value in asdict(trial).items() if key != "id"},
        )
        move(
            position,
            trial.angles[0],
            trial.id,
            "SETUP_ALIGNMENT",
            "cosine",
            150,
            1500,
            output,
            recorder,
            clock,
        )
        position = trial.angles[0]
        hold(position, 1, trial.id, "SETUP_HOLD", output, recorder, clock)
        recorder.event("COUNTDOWN", trial=trial.id, seconds=countdown)
        clock.sleep(countdown)
        recorder.event("TEST_START", trial=trial.id, number=number)
        trial_hold = hold_seconds if trial.hold is None else trial.hold
        if len(trial.angles) == 1:
            hold(position, trial_hold, trial.id, "STATIC_HOLD", output, recorder, clock)
        else:
            for cycle in range(1, cycles + 1):
                for index, target in enumerate(trial.angles[1:], 1):
                    phase = f"C{cycle}_MOVE{index}"
                    move(
                        position,
                        target,
                        trial.id,
                        phase,
                        trial.profile,
                        trial.speed,
                        trial.accel,
                        output,
                        recorder,
                        clock,
                    )
                    position = target
                    hold(position, trial_hold, trial.id, phase + "_HOLD", output, recorder, clock)
        if trial.release:
            recorder.event(
                "RELEASE_START",
                trial=trial.id,
                seconds=5,
                note="PWM disabled; support head if needed",
            )
            output.release()
            recorder.released(trial.id)
            clock.sleep(5)
        recorder.event("TEST_END", trial=trial.id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("quick", "full", "custom"), default="quick")
    parser.add_argument(
        "--case", action="append", default=[], help="Run a case ID; repeat to select several"
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--list", action="store_true", help="Print available trials without opening hardware"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logging instantly with simulated hardware/time",
    )
    parser.add_argument(
        "--pause-between",
        action="store_true",
        help="Wait for Enter before each trial for separate clips",
    )
    parser.add_argument(
        "--include-release",
        action="store_true",
        help="Add a held-vs-PWM-off comparison; the head can drift",
    )
    parser.add_argument(
        "--hold", type=float, default=3, help="Powered hold after each move, 0.5..30 seconds"
    )
    parser.add_argument("--countdown", type=float, default=3)
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--start", type=float, default=75, help="Custom trial start angle")
    parser.add_argument("--end", type=float, default=105, help="Custom trial end angle")
    parser.add_argument("--speed", type=float, default=150, help="Custom peak command speed, deg/s")
    parser.add_argument(
        "--accel", type=float, default=1500, help="Custom peak command acceleration, deg/s squared"
    )
    parser.add_argument(
        "--profile", choices=("direct", "linear", "cosine", "minjerk"), default="cosine"
    )
    args = parser.parse_args(argv)
    for key, low, high in (
        ("hold", 0.5, 30),
        ("countdown", 0, 15),
        ("speed", 1, 600),
        ("accel", 1, 60000),
        ("start", 0, 180),
        ("end", 0, 180),
    ):
        value = getattr(args, key)
        if not math.isfinite(value) or not low <= value <= high:
            parser.error(f"--{key} must be finite and within {low}..{high}")
    if not 1 <= args.cycles <= 10:
        parser.error("--cycles must be 1..10")
    config_path = args.config or ROOT / "config/robot.json"
    if args.config is None and not config_path.exists():
        config_path = ROOT / "config/robot.example.json"
    config = load_config(config_path)
    trials = build_trials(
        args.suite, args.start, args.end, args.speed, args.accel, args.profile, args.include_release
    )
    try:
        trials, skipped = select_trials(trials, config.servos["head"], args.case)
    except ValueError as error:
        parser.error(str(error))
    print(
        "Head channel:",
        config.servos["head"].channel,
        "| PWM: 50 Hz | commanded angles, no position/current measurement",
    )
    print("Trials:", ", ".join(trial.id for trial in trials))
    if skipped:
        print("Skipped outside calibrated limits:", ", ".join(skipped))
    if args.list:
        for trial in trials:
            speed_text = (
                "servo natural response"
                if trial.profile == "direct"
                else f"{trial.speed:g} deg/s cap"
            )
            accel_text = (
                f"{trial.accel:g} deg/s^2 cap"
                if trial.profile in ("cosine", "minjerk")
                else "unbounded at corners"
            )
            print(
                f"{trial.id:12} {trial.label}: {trial.angles}; {trial.profile}; speed={speed_text}, acceleration={accel_text}"
            )
        return 0
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    directory = args.output or ROOT / ".cache/head-motion-tests" / timestamp
    directory.mkdir(parents=True, exist_ok=False)
    manifest = dict(
        version=1,
        simulated=args.dry_run,
        created_utc=timestamp,
        head=asdict(config.servos["head"]),
        pca_address=config.pca_address,
        pwm_hz=50,
        update_hz=50,
        hold_seconds=args.hold,
        countdown_seconds=args.countdown,
        cycles=args.cycles,
        trials=[asdict(trial) for trial in trials],
        skipped=skipped,
        notes="Commanded positions/PWM only; no physical position or current sensors. Hold logs do not rewrite unchanged PWM. Direct/linear profiles do not bound acceleration.",
    )
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print("Logs:", directory, flush=True)
    clock = Clock(args.dry_run)
    output, recorder = HeadOutput(config, args.dry_run), Recorder(directory, clock)
    previous_term = signal.getsignal(signal.SIGTERM)

    def interrupted(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    result, opened = 0, False
    try:
        output.open()
        opened = True
        recorder.event(
            "RUN_START",
            simulated=args.dry_run,
            note="Film the terminal and head together; match trial IDs and elapsed seconds",
        )
        run_trials(
            trials,
            output,
            recorder,
            clock,
            args.hold,
            args.cycles,
            args.countdown,
            args.pause_between and not args.dry_run,
        )
        recorder.event("RUN_COMPLETE")
    except KeyboardInterrupt:
        recorder.event("RUN_INTERRUPTED")
        result = 130
    except Exception as error:
        recorder.event("RUN_ERROR", message=str(error))
        raise
    finally:
        try:
            output.close()
            if opened:
                recorder.released("CLEANUP")
                recorder.event("OUTPUT_OFF")
        finally:
            recorder.close()
            signal.signal(signal.SIGTERM, previous_term)
    print(f"Finished. Send the video with trial IDs and this log folder: {directory}", flush=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
