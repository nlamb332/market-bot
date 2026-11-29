import math
import struct
import wave

from market_bot.speech_cues import SpeechTimeline


def write_wav(path, rate=1000, channels=1, width=2, samples=None):
    samples = samples or []
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        if width == 2:
            wav.writeframes(struct.pack("<" + "h" * len(samples), *samples))
        elif width == 1:
            wav.writeframes(bytes(samples))
        elif width == 4:
            wav.writeframes(struct.pack("<" + "i" * len(samples), *samples))


def tone(rate, seconds, amplitude=12000):
    return [
        round(amplitude * math.sin(2 * math.pi * 180 * n / rate))
        for n in range(round(rate * seconds))
    ]


def test_speech_pause_speech_cues_follow_cached_wave_energy(tmp_path):
    path = tmp_path / "voice.wav"
    samples = tone(1000, 0.8) + [0] * 800 + tone(1000, 0.8, 8000)
    write_wav(path, samples=samples)

    timeline = SpeechTimeline.from_wav(path)

    assert timeline.duration == 2.4
    assert SpeechTimeline.from_wav(path) is timeline
    assert timeline.sample(0.3)[0] is False
    assert 0 <= timeline.sample(0.3)[1] <= 1
    assert timeline.sample(1.2) == (True, 0.0)
    assert timeline.sample(2.1)[0] is False
    assert timeline.sample(2.1)[1] > 0
    assert timeline.sample(3.0) == (True, 0.0)


def test_silence_empty_missing_and_non_file_input_have_no_cues(tmp_path):
    silent = tmp_path / "silent.wav"
    write_wav(silent, samples=[0] * 3000)
    empty = tmp_path / "empty.wav"
    write_wav(empty)

    for timeline in (
        SpeechTimeline.from_wav(silent),
        SpeechTimeline.from_wav(empty),
        SpeechTimeline.from_wav(tmp_path / "missing.wav"),
        SpeechTimeline.from_wav("simulation text"),
    ):
        assert timeline.sample(0.2) == (True, 0.0)


def test_unsupported_channel_and_pcm_formats_return_silent_timeline(tmp_path):
    stereo = tmp_path / "stereo.wav"
    write_wav(stereo, channels=2, samples=[1000] * 1000)
    pcm8 = tmp_path / "pcm8.wav"
    write_wav(pcm8, width=1, samples=[200] * 1000)
    pcm32 = tmp_path / "pcm32.wav"
    write_wav(pcm32, width=4, samples=[100000] * 1000)

    for path in (stereo, pcm8, pcm32):
        assert SpeechTimeline.from_wav(path).sample(0.2) == (True, 0.0)


def test_long_file_is_covered_to_its_end_with_bounded_timeline(tmp_path):
    path = tmp_path / "long.wav"
    # 6,000 seconds at a low sample rate keeps the fixture small while forcing
    # adaptive buckets and exercising end-of-file lookup.
    write_wav(path, rate=100, samples=[0] * 600_000)

    timeline = SpeechTimeline.from_wav(path)

    assert timeline.duration == 6000
    assert timeline.hop_seconds > 0.04
    assert len(timeline._energy) <= 120_000
    assert timeline.sample(5999.0) == (True, 0.0)
