# Firmware / Raspberry Pi software

[Project](../README.md) | [Mechanical model](../hardware/README.md) | [Electronics and wiring](../hardware/electronics/README.md) | [Operations guide](../docs/operations.md)

Market Bot runs a Python application on Raspberry Pi OS. The application controls the PCA9685 and SSD1306 devices; there is no separate microcontroller firmware image to flash.

## Software map

| Location | Responsibility |
| --- | --- |
| [`src/market_bot/`](../src/market_bot/) | Application, offline speech recognition, response routing, speech playback, servo motion, and eye animation |
| [`config/robot.example.json`](../config/robot.example.json) | Versioned hardware/audio defaults; copy to ignored `config/robot.json` for local calibration |
| [`data/responses.json`](../data/responses.json) | Prewritten lessons, category aliases, identity guide, and fallback text |
| [`scripts/`](../scripts/) | Pi installation, recognition/voice setup, servo calibration, diagnostics, and service installation |
| [`deploy/market-bot.service.in`](../deploy/market-bot.service.in) | Boot-service template |
| [`pyproject.toml`](../pyproject.toml) | Python version and dependency declarations |
| [`tests/`](../tests/) | Automated software tests |

Vosk converts microphone audio to text. Python matches wake phrases and topics to stored answers. Piper synthesizes and caches spoken answers. The application drives eye/head/arm animation around the listening and speech states. Runtime operation is offline after the OS dependencies and models have been installed.

## Install and run

Use a Pi with working ReSpeaker V2.0 audio drivers and I2C enabled; `setup_pi.sh` retains that working driver/routing.

```bash
git clone https://github.com/nlamb332/market-bot.git ~/market-bot
cd ~/market-bot
bash scripts/setup_pi.sh
.venv/bin/python -m market_bot --doctor
```

Verify the [wiring](../hardware/electronics/wiring.md), then follow [joint calibration](../docs/operations.md#joint-limits-and-physical-validation) before running animation. The versioned defaults use head/arm channels 0/1/2, a 90-degree neutral, and commanded 45-135 degree limits. Actual safe travel depends on the assembled mechanism and pulse calibration. `config/robot.json` on the Pi is the active local configuration.

```bash
.venv/bin/python -m market_bot --once --diagnostic-transcripts
```

Say "Hello Market Bot", wait for acknowledgement, then ask "Tell me about positioning". The robot answers once, then returns to waiting for the wake phrase. Transcript logging is enabled only by the diagnostic flag above.

## Detailed operations

- [Installation and model setup](../docs/operations.md#install-on-the-pi)
- [Updating an existing installation](../docs/operations.md#update-an-existing-installation-from-a-release-archive)
- [Joint limits and calibration](../docs/operations.md#joint-limits-and-physical-validation)
- [Speech and recognition checks](../docs/operations.md#voice-and-recognition-checks)
- [Editing categories and lessons](../docs/operations.md#editable-categories-and-answers)
- [Boot service](../docs/operations.md#automatic-startup)

Speech models, generated audio, caches, local configuration, and the Python virtual environment are generated/installed locally and excluded from Git. Updating the CAD does not require reflashing or changing the Pi software.
