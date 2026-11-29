#!/usr/bin/env bash
set -euo pipefail
MARKET_BOT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$MARKET_BOT_ROOT"
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev build-essential espeak-ng alsa-utils i2c-tools
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[pi]'
if [[ ! -e config/robot.json ]]; then
    cp config/robot.example.json config/robot.json
fi
.venv/bin/python scripts/download_model.py
.venv/bin/python scripts/setup_voice.py
.venv/bin/python -m pip freeze > requirements.installed.txt
.venv/bin/python -m market_bot --doctor
printf '\nSetup complete. Review config/robot.json, then test in the foreground.\n'
printf 'Enable automatic boot only after testing: bash scripts/install_service.sh\n'
