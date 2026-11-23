import array
import sys
import threading
from types import SimpleNamespace

import pytest

from market_bot import audio
from market_bot.config import AudioConfig, RobotConfig
from market_bot.hardware import PiHardware
from market_bot.motion import Eye, render_eye


def test_alsa_device_uses_card_identity_not_number(monkeypatch):
    listing = (
        "card 0: vc4hdmi [HDMI], device 0: test\ncard 1: seeed2micvoicec [HAT], device 0: test\n"
    )
    monkeypatch.setattr(audio.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=listing))
    assert audio.find_card("seeed") == "seeed2micvoicec"
    with pytest.raises(RuntimeError):
        audio.find_card("unknown")


def test_pcm_selects_configured_microphone_without_phase_averaging():
    samples = array.array("h", [100, -200, 300, -400])
    if sys.byteorder != "little":
        samples.byteswap()
    assert audio.select_channel(samples.tobytes(), 2, 1) == b"\x38\xff\x70\xfe"
    with pytest.raises(ValueError):
        audio.select_channel(b"123", 2, 1)


def test_pausing_and_resuming_discard_buffered_speaker_audio():
    mic = audio.Microphone(AudioConfig())
    mic.queue.put(b"old speech")
    mic.set_paused(True)
    assert mic.queue.empty()
    generation = mic.generation
    mic.queue.put(b"old speech")
    mic.set_paused(False)
    assert mic.queue.empty()
    assert mic.generation > generation


def test_oled_writes_are_chunked_and_identical_on_separate_addresses():
    hardware = PiHardware(RobotConfig())
    hardware.displays = [(0x3C, None), (0x3D, None)]
    writes = []
    hardware._write = lambda address, payload: writes.append((address, payload))
    hardware.eyes(Eye(0.5, 0.2))
    while hardware.pump():
        pass
    assert all(len(payload) <= 33 for _, payload in writes)
    for address in (0x3C, 0x3D):
        data = b"".join(payload[1:] for a, payload in writes if a == address and payload[0] == 0x40)
        assert data == render_eye(Eye(0.5, 0.2))


def test_shutdown_attempts_other_channels_after_a_release_error():
    hardware = PiHardware(RobotConfig())
    released = []

    class Channel:
        def __init__(self, index):
            self.index = index

        @property
        def duty_cycle(self):
            return 0

        @duty_cycle.setter
        def duty_cycle(self, value):
            released.append(self.index)
            if self.index == 0:
                raise OSError("simulated I2C fault")

    hardware.pca = SimpleNamespace(
        channels=[Channel(i) for i in range(3)], deinit=lambda: released.append("pca")
    )
    hardware.i2c = SimpleNamespace(deinit=lambda: released.append("bus"))
    hardware.close()
    assert released == [0, 1, 2, "pca", "bus"]


def test_service_stop_during_playback_is_not_reported_as_speaker_failure(monkeypatch):
    cancelled = threading.Event()
    cancelled.set()
    process = SimpleNamespace(poll=lambda: -15, returncode=-15, stdout=None, stderr=None)
    monkeypatch.setattr(audio.subprocess, "Popen", lambda *a, **k: process)
    speech = object.__new__(audio.Speech)
    speech.card = "seeed2micvoicec"
    speech.play("cached.wav", cancelled, lambda: None)
