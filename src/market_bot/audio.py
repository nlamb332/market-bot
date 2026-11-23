"""ALSA audio with stable card IDs, bounded capture, and cached offline TTS."""

import array
import hashlib
import logging
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LOG = logging.getLogger(__name__)


def find_card(needle, capture=False):
    tool = "arecord" if capture else "aplay"
    listing = subprocess.run([tool, "-l"], check=True, capture_output=True, text=True, timeout=10)
    cards = re.findall(r"card\s+\d+:\s+(\S+)\s+\[", listing.stdout)
    matches = list(dict.fromkeys(c for c in cards if needle.casefold() in c.casefold()))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {tool} HAT card containing {needle!r}; found {matches}")
    return matches[0]


def stop_process(process):
    if process is None:
        return
    try:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
    finally:
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def select_channel(data, channels, channel):
    if len(data) % (2 * channels):
        raise ValueError("PCM chunk is not frame-aligned")
    if channels == 1:
        return data
    samples = array.array("h")
    samples.frombytes(data)
    if sys.byteorder != "little":
        samples.byteswap()
    mono = samples[channel::channels]
    if sys.byteorder != "little":
        mono.byteswap()
    return mono.tobytes()


class Microphone:
    def __init__(self, config):
        self.config = config
        self.queue = queue.Queue(maxsize=20)
        self.gate = threading.Lock()
        self.paused = True
        self.generation = 0
        self.stop = threading.Event()
        self.error = None
        self.process = self.thread = None
        self._diagnostics = None

    def start(self):
        card = find_card(self.config.card_contains, capture=True)
        self._diagnostics = tempfile.TemporaryFile()
        try:
            self.process = subprocess.Popen(
                [
                    "arecord",
                    "-q",
                    "-D",
                    f"plughw:CARD={card},DEV=0",
                    "-t",
                    "raw",
                    "-f",
                    "S16_LE",
                    "-r",
                    str(self.config.sample_rate),
                    "-c",
                    str(self.config.capture_channels),
                ],
                stdout=subprocess.PIPE,
                stderr=self._diagnostics,
            )
            self.thread = threading.Thread(
                target=self._reader, name="market-bot-capture", daemon=True
            )
            self.thread.start()
            LOG.info("Microphone: %s, channel %s", card, self.config.microphone_channel)
        except BaseException:
            self.close()
            raise

    def _reader(self):
        block_bytes = self.config.sample_rate // 10 * self.config.capture_channels * 2
        try:
            pending = bytearray()
            generation = self.generation
            while not self.stop.is_set():
                if not pending:
                    with self.gate:
                        generation = self.generation
                data = self.process.stdout.read(block_bytes - len(pending))
                if not data:
                    if not self.stop.is_set():
                        self._diagnostics.seek(0)
                        message = self._diagnostics.read().decode(errors="replace")[-2000:]
                        raise RuntimeError(f"Microphone capture stopped: {message}")
                    return
                pending.extend(data)
                if len(pending) < block_bytes:
                    continue
                mono = select_channel(
                    pending, self.config.capture_channels, self.config.microphone_channel
                )
                pending.clear()
                with self.gate:
                    if not self.paused and generation == self.generation:
                        try:
                            self.queue.put_nowait(mono)
                        except queue.Full:
                            try:
                                self.queue.get_nowait()
                            except queue.Empty:
                                pass
                            self.queue.put_nowait(mono)
        except BaseException as error:
            if not self.stop.is_set():
                self.error = error

    def set_paused(self, paused):
        with self.gate:
            self.paused = paused
            self.generation += 1
            while True:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    break

    def read(self, timeout=0.2):
        if self.error is not None:
            raise RuntimeError("Microphone worker failed") from self.error
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self.stop.set()
        if self.process is not None:
            # Termination wakes the blocking pipe reader before its stream is closed.
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2)
            if self.thread is not None:
                self.thread.join(2)
            stop_process(self.process)
        if self._diagnostics is not None:
            self._diagnostics.close()


class Speech:
    def __init__(self, config, cache_dir):
        self.config, self.cache_dir = config, Path(cache_dir)
        for tool in ("espeak-ng", "aplay", "amixer"):
            if shutil.which(tool) is None:
                raise RuntimeError(f"Missing {tool}; run scripts/setup_pi.sh")
        self.card = find_card(config.card_contains)
        subprocess.run(
            ["amixer", "-c", self.card, "sset", "PCM", f"{config.pcm_volume}%"],
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=10,
        )
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def prepare(self, text):
        signature = f"espeak-ng-v1|{self.config.voice}|{self.config.words_per_minute}|{text}"
        path = self.cache_dir / (hashlib.sha256(signature.encode()).hexdigest() + ".wav")
        if path.exists() and path.stat().st_size > 44:
            return path
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.cache_dir, suffix=".wav", delete=False
            ) as stream:
                temporary = Path(stream.name)
            subprocess.run(
                [
                    "espeak-ng",
                    "-v",
                    self.config.voice,
                    "-s",
                    str(self.config.words_per_minute),
                    "-a",
                    "100",
                    "-w",
                    str(temporary),
                    "--",
                    text,
                ],
                check=True,
                timeout=30,
            )
            temporary.replace(path)
            return path
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def play(self, prepared, cancelled, health_check):
        process = subprocess.Popen(
            ["aplay", "-q", "-D", f"plughw:CARD={self.card},DEV=0", str(prepared)]
        )
        try:
            while process.poll() is None:
                health_check()
                if cancelled.wait(0.05):
                    return
            if process.returncode and not cancelled.is_set():
                raise RuntimeError(f"Speaker playback failed with exit code {process.returncode}")
        finally:
            stop_process(process)


class SimSpeech:
    def prepare(self, text):
        return text

    def play(self, prepared, cancelled, health_check):
        print(f"MARKET BOT: {prepared}", flush=True)
        deadline = time.monotonic() + min(5, max(1.5, len(prepared.split()) / 3))
        while time.monotonic() < deadline and not cancelled.wait(0.05):
            health_check()
