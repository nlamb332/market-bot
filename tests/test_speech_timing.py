import struct
import wave

import pytest

from market_bot.speech_timing import analyze_wav, estimated_timeline


def write_wav(path, segments, channels=1, width=2, rate=16000):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        for amplitude, seconds in segments:
            count = round(seconds * rate)
            if width == 2:
                value = struct.pack("<h", amplitude)
            elif width == 1:
                value = bytes((amplitude,))
            else:
                raise AssertionError("helper supports only 8 or 16 bit samples")
            wav.writeframes(value * count * channels)


def test_silence_has_duration_and_no_phrases(tmp_path):
    path = tmp_path / "silence.wav"
    write_wav(path, [(0, 1.0)])
    assert analyze_wav(path).duration == 1.0
    assert analyze_wav(path).phrases == ()


def test_leading_trailing_silence_and_phrase_gap(tmp_path):
    path = tmp_path / "phrases.wav"
    write_wav(path, [(0, 0.3), (9000, 0.4), (0, 0.25), (9000, 0.3), (0, 0.4)])
    timeline = analyze_wav(path)
    assert timeline.duration == pytest.approx(1.65)
    assert len(timeline.phrases) == 2
    assert timeline.phrases[0][0] == pytest.approx(0.3, abs=0.02)
    assert timeline.phrases[0][1] == pytest.approx(0.7, abs=0.02)
    assert timeline.phrases[1][0] == pytest.approx(0.95, abs=0.02)
    assert timeline.phrases[1][1] == pytest.approx(1.25, abs=0.02)


def test_short_intra_phrase_gaps_merge_and_stereo_supported(tmp_path):
    path = tmp_path / "stereo.wav"
    write_wav(path, [(0, 0.1), (5000, 0.2), (0, 0.1), (5000, 0.2)], channels=2)
    assert len(analyze_wav(path).phrases) == 1


@pytest.mark.parametrize(("gap", "expected_phrases"), [(0.18, 1), (0.20, 2)])
def test_gap_boundary(tmp_path, gap, expected_phrases):
    path = tmp_path / f"gap-{gap}.wav"
    write_wav(path, [(9000, 0.2), (0, gap), (9000, 0.2)])
    assert len(analyze_wav(path).phrases) == expected_phrases


def test_near_silent_quantization_noise_is_not_speech(tmp_path):
    path = tmp_path / "quiet-noise.wav"
    write_wav(path, [(2, 0.5)])
    assert analyze_wav(path).phrases == ()


def test_8_bit_pcm_supported(tmp_path):
    path = tmp_path / "eight-bit.wav"
    write_wav(path, [(128, 0.1), (240, 0.3)], width=1)
    assert len(analyze_wav(path).phrases) == 1


def test_unsupported_compression_raises(tmp_path):
    path = tmp_path / "empty.wav"
    write_wav(path, [(0, 0.1)])
    contents = bytearray(path.read_bytes())
    contents[20:22] = b"\x07\x00"  # WAV format tag for unsupported μ-law.
    path.write_bytes(contents)
    with pytest.raises(wave.Error, match="unknown format"):
        analyze_wav(path)


def test_simulated_duration_bounds_and_override():
    assert estimated_timeline("hi").duration == 1.5
    assert estimated_timeline("word " * 30).duration == 5
    assert estimated_timeline("word", 2.75).phrases == ((0.0, 2.75),)
