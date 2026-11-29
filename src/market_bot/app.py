"""Market Bot lifecycle and CLI; hardware dependencies are loaded only on the Pi."""

import argparse
import importlib.metadata
import logging
import os
import random
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from .animation import Animation
from .audio import SimSpeech, Speech, find_card
from .config import load_config
from .hardware import PiHardware, SimHardware
from .ownership import ControllerLock
from .recognition import Recognizer, TextRecognizer
from .responses import ResponseBank, wake_tail

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def state(name):
    LOG.info("State: %s", name)


def session(config, bank, animation, speech, recognition, cancelled, once=False, text=None):
    """One question per wake, with recognition paused during gestures/playback."""
    recognition.start()
    try:
        while not cancelled.is_set():
            animation.check()
            animation.set_mode("idle")
            recognition.resume()
            state("sleeping")
            if text is None:
                tail = recognition.wait_wake(cancelled, animation.check)
            else:
                tail = wake_tail(text, [config.wake_phrase, *config.wake_aliases])
                if tail is None or not tail:
                    raise ValueError("--text must include the wake phrase and a question/topic")
            recognition.pause()
            if tail is None or cancelled.is_set():
                break
            state("wake_confirmation")
            animation.set_mode("wake")
            if not animation.wait(cancelled):
                break
            question = tail
            if not question:
                recognition.resume("question")
                animation.set_mode("listening")
                state("listening")
                question = recognition.question(cancelled, animation.check)
                recognition.pause()
                animation.set_mode("settle")
                if not animation.wait(cancelled):
                    break
            if cancelled.is_set():
                break
            if question:
                response = bank.choose(question)
                LOG.info(
                    "Selected response kind=%s category=%s lesson=%s",
                    response.kind,
                    response.category_id,
                    response.lesson_id,
                )
                animation.set_mode("thinking")
                prepared = speech.prepare(response.text)
                timeline = speech.timeline(prepared)
                if cancelled.is_set():
                    break
                animation.set_speech(prepared)
                state("speaking")
                try:
                    speech.play(
                        prepared,
                        cancelled,
                        animation.check,
                        on_start=partial(animation.start_talking, timeline),
                    )
                    if not cancelled.is_set():
                        bank.mark_spoken(response)
                finally:
                    if not cancelled.is_set():
                        animation.set_mode("settle")
                        animation.wait(cancelled)
                cancelled.wait(config.audio.cooldown_seconds)
            else:
                LOG.info("Question timed out; returning to wake listening")
                animation.set_mode("idle")
            if once or text is not None:
                break
    finally:
        recognition.pause()


def boot_key():
    path = Path("/proc/sys/kernel/random/boot_id")
    return path.read_text().strip() if path.exists() else None


def startup_required(marker, key):
    if key is None:
        return True
    return not marker.is_file() or marker.read_text().strip() != key


def doctor(config, root, simulate):
    print("Configuration: valid")
    print("Servo channels:", {k: s.channel for k, s in config.servos.items()})
    if simulate:
        print("Simulation: hardware, audio, and model checks skipped")
        return
    for name in (
        "Adafruit-Blinka",
        "adafruit-circuitpython-pca9685",
        "adafruit-circuitpython-ssd1306",
        "vosk",
        "cffi",
    ):
        print(name, importlib.metadata.version(name))
    from vosk import KaldiRecognizer  # noqa: F401

    if config.audio.tts_engine == "piper":
        print("piper-tts", importlib.metadata.version("piper-tts"))
        from piper import PiperVoice  # noqa: F401

        from .tts import SpeechCache

        SpeechCache(config.audio, root / ".cache/speech", root).validate()
        print("Neural voice:", config.audio.piper_model)

    model = Path(config.model_path)
    if not model.is_absolute():
        model = root / model
    if not (model / "am/final.mdl").is_file():
        raise RuntimeError("Speech model is missing; run scripts/download_model.py")
    print("Playback card:", find_card(config.audio.card_contains))
    print("Capture card:", find_card(config.audio.card_contains, capture=True))
    import board

    bus = board.I2C()
    try:
        # Scan only: constructing a PCA9685 object would reset its outputs.
        import time

        deadline = time.monotonic() + 2
        while not bus.try_lock():
            if time.monotonic() >= deadline:
                raise RuntimeError("I2C is busy")
            time.sleep(0.01)
        try:
            addresses = bus.scan()
        finally:
            bus.unlock()
        print("I2C addresses:", [hex(a) for a in addresses])
        if config.pca_address not in addresses:
            raise RuntimeError("PCA9685 not detected")
        if not set(config.oled_addresses).intersection(addresses):
            raise RuntimeError("OLED not detected")
    finally:
        bus.deinit()
    print("Software/device checks passed. No servo movement or audio waveform was tested.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline Market Bot; existing PCA9685 wiring")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--responses", type=Path, default=ROOT / "data/responses.json")
    parser.add_argument(
        "--simulate", action="store_true", help="No hardware, mic, model, or audio devices"
    )
    parser.add_argument("--text", help="One text interaction, including Hello Market Bot")
    parser.add_argument("--once", action="store_true", help="Exit after one wake/question cycle")
    parser.add_argument(
        "--skip-startup", action="store_true", help="Skip the ten-second startup animation"
    )
    parser.add_argument("--startup-once-per-boot", action="store_true")
    parser.add_argument(
        "--doctor", action="store_true", help="Validate devices without moving servos"
    )
    parser.add_argument("--seed", type=int)
    parser.add_argument(
        "--diagnostic-transcripts", action="store_true", help="Opt in to transcript logging"
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config_path = args.config or ROOT / "config/robot.json"
    if args.config is None and not config_path.exists():
        config_path = ROOT / "config/robot.example.json"
    cancelled = threading.Event()
    animation = recognition = None
    loader = None
    future = None
    ownership = None
    previous_term = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, lambda *_: cancelled.set())
    try:
        config = load_config(config_path)
        history_path = None if args.simulate else ROOT / ".cache/response-history.json"
        bank = ResponseBank.load(
            args.responses, random.Random(args.seed), history_path, config.wake_phrase
        )
        LOG.info("Loaded %s editable categories", len(bank.categories))
        if not args.simulate:
            ownership = ControllerLock()
            ownership.acquire()
        if args.doctor:
            doctor(config, ROOT, args.simulate)
            return 0
        speech = (
            SimSpeech() if args.simulate else Speech(config.audio, ROOT / ".cache/speech", ROOT)
        )
        hardware = SimHardware(config) if args.simulate else PiHardware(config)
        animation = Animation(config, hardware, seed=args.seed)
        if args.simulate or args.text is not None:
            recognition = TextRecognizer(config)
        else:
            loader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-bot-model")
            future = loader.submit(
                Recognizer, config, ROOT, args.diagnostic_transcripts, bank.recognition_phrases()
            )
        animation.start()
        marker = Path(os.environ.get("RUNTIME_DIRECTORY", str(ROOT / ".cache"))) / "startup-boot-id"
        key = boot_key()
        if not args.skip_startup and (
            not args.startup_once_per_boot or startup_required(marker, key)
        ):
            state("startup")
            animation.set_mode("startup")
            if not animation.wait(cancelled):
                return 0
            if args.startup_once_per_boot and key is not None:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(key, encoding="ascii")
        if recognition is None:
            recognition = future.result()
        if not cancelled.is_set():
            session(config, bank, animation, speech, recognition, cancelled, args.once, args.text)
        return 0
    except KeyboardInterrupt:
        cancelled.set()
        return 0
    except Exception:
        LOG.exception("Market Bot stopped because a component failed")
        return 1
    finally:
        cancelled.set()
        if recognition is not None:
            try:
                recognition.close()
            except Exception:
                LOG.exception("Microphone cleanup failed")
        if animation is not None:
            animation.close()
        if loader is not None:
            loader.shutdown(wait=True, cancel_futures=True)
        if ownership is not None:
            ownership.close()
        state("stopped")
        signal.signal(signal.SIGTERM, previous_term)


if __name__ == "__main__":
    sys.exit(main())
