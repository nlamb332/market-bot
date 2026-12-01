"""Validated configuration; importing this module never opens hardware."""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_WAKE_ALIASES = ("hello market bought", "a market bot", "a market bought")


def finite(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be finite and between {low} and {high}")


@dataclass(frozen=True)
class ServoConfig:
    channel: int
    min_us: float = 750
    max_us: float = 2250
    min_angle: float = 45
    max_angle: float = 135
    neutral: float = 90
    inverted: bool = False
    talk_amplitude: float = 14
    max_speed: float = 150
    max_acceleration: float = 7500

    def __post_init__(self):
        if type(self.channel) is not int or not 0 <= self.channel <= 15:
            raise ValueError("Servo channel must be an integer from 0 to 15")
        for key in ("min_us", "max_us"):
            finite(getattr(self, key), key, 400, 2600)
        if self.min_us >= self.max_us:
            raise ValueError("min_us must be less than max_us")
        for key in ("min_angle", "max_angle", "neutral"):
            finite(getattr(self, key), key, 0, 180)
        if (
            not self.min_angle < self.max_angle
            or not self.min_angle <= self.neutral <= self.max_angle
        ):
            raise ValueError("Neutral must lie within ordered servo soft limits")
        finite(self.talk_amplitude, "talk_amplitude", 0, 180)
        finite(self.max_speed, "max_speed", 1, 600)
        finite(self.max_acceleration, "max_acceleration", 1, 60000)
        if type(self.inverted) is not bool:
            raise ValueError("inverted must be true or false")

    def clamp(self, angle):
        finite(angle, "angle", -10000, 10000)
        return max(self.min_angle, min(self.max_angle, angle))

    def pulse_us(self, angle):
        fraction = self.clamp(angle) / 180.0
        if self.inverted:
            fraction = 1 - fraction
        return self.min_us + fraction * (self.max_us - self.min_us)


@dataclass(frozen=True)
class AudioConfig:
    card_contains: str = "seeed"
    pcm_volume: int = 100
    voice: str = "en-us"
    words_per_minute: int = 150
    tts_engine: str = "piper"
    piper_model: str = "models/piper/en_US-kusal-medium.onnx"
    length_scale: float = 1.1
    sentence_silence: float = 0.20
    speech_rate: float = 0.8
    sample_rate: int = 16000
    capture_channels: int = 2
    microphone_channel: int = 1
    cooldown_seconds: float = 0.35

    def __post_init__(self):
        if not isinstance(self.card_contains, str) or not self.card_contains.strip():
            raise ValueError("audio.card_contains must identify the HAT")
        if not isinstance(self.voice, str) or not self.voice.strip():
            raise ValueError("audio.voice must not be empty")
        if self.tts_engine not in ("piper", "espeak"):
            raise ValueError("audio.tts_engine must be piper or espeak")
        if not isinstance(self.piper_model, str) or not self.piper_model.strip():
            raise ValueError("audio.piper_model must not be empty")
        finite(self.length_scale, "audio.length_scale", 0.5, 2)
        finite(self.sentence_silence, "audio.sentence_silence", 0, 1)
        finite(self.speech_rate, "audio.speech_rate", 0.5, 2)
        for key, low, high in (
            ("pcm_volume", 0, 100),
            ("words_per_minute", 80, 300),
            ("capture_channels", 1, 2),
            ("microphone_channel", 0, 1),
        ):
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"audio.{key} must be an integer in {low}..{high}")
        if self.sample_rate != 16000:
            raise ValueError("This implementation uses 16000 Hz recognition audio")
        if self.microphone_channel >= self.capture_channels:
            raise ValueError("microphone_channel must identify an available capture channel")
        finite(self.cooldown_seconds, "cooldown_seconds", 0, 3)


@dataclass(frozen=True)
class RobotConfig:
    servos: dict[str, ServoConfig] = field(
        default_factory=lambda: {
            "head": ServoConfig(0, max_speed=400, max_acceleration=20000),
            "left_arm": ServoConfig(1, min_angle=45, max_angle=135, talk_amplitude=45),
            "right_arm": ServoConfig(2, min_angle=45, max_angle=135, talk_amplitude=45),
        }
    )
    audio: AudioConfig = field(default_factory=AudioConfig)
    wake_phrase: str = "Hello Market Bot"
    wake_aliases: tuple[str, ...] = DEFAULT_WAKE_ALIASES
    wake_angle: float = 120
    startup_amplitude: float = 30
    question_timeout: float = 8
    max_utterance_seconds: float = 15
    model_path: str = "models/vosk-model-small-en-us-0.15"
    pca_address: int = 0x40
    oled_addresses: tuple[int, ...] = (0x3C, 0x3D)
    oled_height: int = 32

    def __post_init__(self):
        if set(self.servos) != {"head", "left_arm", "right_arm"}:
            raise ValueError("Exactly head, left_arm, and right_arm servo entries are required")
        if len({s.channel for s in self.servos.values()}) != 3:
            raise ValueError("Each servo must have a distinct PCA9685 channel")
        if not isinstance(self.wake_phrase, str) or not self.wake_phrase.strip():
            raise ValueError("wake_phrase must not be empty")
        if not any(c.isalnum() for c in self.wake_phrase):
            raise ValueError("wake_phrase must contain words")
        if any(not isinstance(a, str) or not a.strip() for a in self.wake_aliases):
            raise ValueError("wake_aliases must be nonempty strings")
        if any(not any(c.isalnum() for c in a) for a in self.wake_aliases):
            raise ValueError("wake_aliases must contain words")
        finite(self.wake_angle, "wake_angle", 0, 180)
        for name in ("left_arm", "right_arm"):
            spec = self.servos[name]
            if not spec.min_angle <= self.wake_angle <= spec.max_angle:
                raise ValueError(f"wake_angle lies outside {name} soft limits")
        finite(self.startup_amplitude, "startup_amplitude", 0, 45)
        finite(self.question_timeout, "question_timeout", 1, 60)
        finite(self.max_utterance_seconds, "max_utterance_seconds", 1, 60)
        if type(self.pca_address) is not int or not 0x08 <= self.pca_address <= 0x77:
            raise ValueError("Invalid PCA9685 I2C address")
        if not self.oled_addresses or len(set(self.oled_addresses)) != len(self.oled_addresses):
            raise ValueError("OLED address candidates must be distinct and nonempty")
        if any(type(a) is not int or a not in (0x3C, 0x3D) for a in self.oled_addresses):
            raise ValueError("OLED addresses must be 0x3C and/or 0x3D")
        if self.oled_height != 32:
            raise ValueError("This build uses 128x32 OLEDs")
        if not isinstance(self.model_path, str) or not self.model_path:
            raise ValueError("model_path must not be empty")


def load_config(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Robot configuration must be an object")
        if "servos" in data:
            defaults = RobotConfig().servos
            data["servos"] = {
                name: ServoConfig(
                    **{
                        **(
                            {
                                "max_speed": defaults[name].max_speed,
                                "max_acceleration": defaults[name].max_acceleration,
                                "talk_amplitude": defaults[name].talk_amplitude,
                            }
                            if name in defaults
                            else {}
                        ),
                        **value,
                    }
                )
                for name, value in data["servos"].items()
            }
        if "audio" in data:
            data["audio"] = AudioConfig(**data["audio"])
        for key in ("wake_aliases", "oled_addresses"):
            if key in data:
                if not isinstance(data[key], list):
                    raise ValueError(f"{key} must be a list")
                data[key] = tuple(data[key])
        return RobotConfig(**data)
    except (TypeError, AttributeError) as error:
        raise ValueError(f"Invalid robot configuration: {error}") from error
