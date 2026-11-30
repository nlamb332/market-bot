import array
import sys
import threading
from dataclasses import replace
from types import SimpleNamespace

import pytest

from market_bot import audio
from market_bot.config import AudioConfig, RobotConfig
from market_bot.hardware import PiHardware
from market_bot.motion import Eye, render_eye


class OledBus:
    """Small SSD1306 horizontal-addressing emulator for transport tests."""

    def __init__(self):
        self.buffers = {address: bytearray(128 * 4) for address in (0x3C, 0x3D)}
        self.windows = {}
        self.writes = []

    def write(self, address, payload):
        self.writes.append((address, bytes(payload)))
        if payload[0] == 0:
            assert len(payload) == 9
            assert payload[1:4] == bytes((0x20, 0, 0x21))
            assert payload[6] == 0x22
            start, end, page = payload[4], payload[5], payload[7]
            assert payload[8] == page
            self.windows[address] = [start, end, page, start]
            return
        assert payload[0] == 0x40
        start, end, page, col = self.windows[address]
        for value in payload[1:]:
            assert col <= end
            self.buffers[address][page * 128 + col] = value
            col += 1
        self.windows[address][3] = col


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
    bus = OledBus()
    hardware._write = bus.write
    hardware.eyes(Eye(0.5, 0.2))
    while hardware.pump():
        pass
    expected = render_eye(Eye(0.5, 0.2))
    assert all(len(payload) <= 33 for _, payload in bus.writes)
    assert bytes(bus.buffers[0x3C]) == expected
    assert bytes(bus.buffers[0x3D]) == expected
    # The first page's first chunk is set up for both panels before data is
    # sent to either, limiting how far the mirrored eyes can get apart.
    assert [address for address, _ in bus.writes[:4]] == [0x3C, 0x3D, 0x3C, 0x3D]


def _drain(hardware):
    while hardware.pump():
        pass


def test_oled_identical_frame_is_suppressed_and_small_change_is_partial():
    hardware = PiHardware(RobotConfig())
    hardware.displays = [(0x3C, None), (0x3D, None)]
    bus = OledBus()
    hardware._write = bus.write
    eye = Eye(0.5, 0.2)
    hardware.eyes(eye)
    _drain(hardware)
    first_count = len(bus.writes)

    hardware.eyes(eye)
    assert not hardware.pump()
    assert len(bus.writes) == first_count

    changed_eye = Eye(0.5, 0.3)
    hardware.eyes(changed_eye)
    _drain(hardware)
    expected = render_eye(changed_eye)
    assert bytes(bus.buffers[0x3C]) == expected
    assert bytes(bus.buffers[0x3D]) == expected
    delta_writes = bus.writes[first_count:]
    changed_bytes = sum(len(payload) - 1 for _, payload in delta_writes if payload[0] == 0x40)
    assert 0 < changed_bytes < len(expected) * 2
    assert all(len(payload) <= 33 for _, payload in delta_writes)


def test_oled_pending_frame_coalesces_and_can_revert_to_active_snapshot():
    hardware = PiHardware(RobotConfig())
    hardware.displays = [(0x3C, None), (0x3D, None)]
    bus = OledBus()
    hardware._write = bus.write
    a = Eye(0.5, 0.2)
    b = Eye(0.8, 0.3)
    c = Eye(0.2, 0.7)

    hardware.eyes(a)
    assert hardware.pump()  # Start a, but leave its snapshot in flight.
    hardware.eyes(b)
    hardware.eyes(c)  # Replace b with c.
    _drain(hardware)
    assert bytes(bus.buffers[0x3C]) == render_eye(c)
    assert bytes(bus.buffers[0x3D]) == render_eye(c)
    assert len(bus.writes) < 100  # No full-frame b/c snapshots were queued.

    # Returning to the active snapshot cancels the queued frame.
    hardware.eyes(a)
    assert hardware.pump()
    hardware.eyes(b)
    hardware.eyes(a)
    _drain(hardware)
    assert bytes(bus.buffers[0x3C]) == render_eye(a)
    assert bytes(bus.buffers[0x3D]) == render_eye(a)


def test_oled_reverts_to_sent_frame_after_new_snapshot_starts():
    hardware = PiHardware(RobotConfig())
    hardware.displays = [(0x3C, None), (0x3D, None)]
    bus = OledBus()
    hardware._write = bus.write
    first, second = Eye(1, -0.2), Eye(0.4, 0.3)
    hardware.eyes(first)
    _drain(hardware)
    hardware.eyes(second)
    assert hardware.pump()
    # The requested image matches the old shadow, but the in-flight snapshot
    # will change the panels. It must be sent again after that snapshot ends.
    hardware.eyes(first)
    _drain(hardware)
    assert bytes(bus.buffers[0x3C]) == render_eye(first)
    assert bytes(bus.buffers[0x3D]) == render_eye(first)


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


@pytest.mark.parametrize("volume", [100, 65])
def test_playback_restores_volume_after_external_mixer_reset(monkeypatch, volume):
    speech = object.__new__(audio.Speech)
    speech.card = "seeed2micvoicec"
    speech.config = replace(AudioConfig(), pcm_volume=volume)
    mixer = {"volume": 63}
    played = []

    def apply(command, **kwargs):
        assert command == ["amixer", "-c", speech.card, "sset", "PCM", f"{volume}%"]
        assert kwargs["check"] and kwargs["timeout"] == 10
        mixer["volume"] = volume

    def launch(command):
        assert command == ["aplay", "-q", "-D", "plughw:CARD=seeed2micvoicec,DEV=0", "cached.wav"]
        played.append(mixer["volume"])
        return SimpleNamespace(poll=lambda: 0, returncode=0, stdout=None, stderr=None)

    monkeypatch.setattr(audio.subprocess, "run", apply)
    monkeypatch.setattr(audio.subprocess, "Popen", launch)
    for _ in range(2):
        mixer["volume"] = 63  # A boot/session service restores its own mixer state.
        speech.play("cached.wav", threading.Event(), lambda: None)
    assert played == [volume, volume]


def test_playback_does_not_launch_when_volume_restore_fails(monkeypatch):
    speech = object.__new__(audio.Speech)
    speech.card = "seeed2micvoicec"
    speech.config = AudioConfig()

    def fail(*args, **kwargs):
        raise audio.subprocess.CalledProcessError(1, args[0])

    def unexpected_playback(*args, **kwargs):
        pytest.fail("Playback started despite failed mixer configuration")

    monkeypatch.setattr(audio.subprocess, "run", fail)
    monkeypatch.setattr(audio.subprocess, "Popen", unexpected_playback)
    with pytest.raises(audio.subprocess.CalledProcessError):
        speech.play("cached.wav", threading.Event(), lambda: None)
