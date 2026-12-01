#!/usr/bin/env bash
# Run after extracting the update into the existing Market Bot directory.
set -euo pipefail
MARKET_BOT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$MARKET_BOT_ROOT"
test -x .venv/bin/python
test -f config/robot.json
mkdir -p .cache
MARKET_BOT_BACKUP="$(mktemp .cache/robot-before-kusal-XXXXXX.json)"
cp config/robot.json "$MARKET_BOT_BACKUP"
MARKET_BOT_WAS_ACTIVE=0
if systemctl is-active --quiet market-bot; then
    sudo systemctl stop market-bot
    MARKET_BOT_WAS_ACTIVE=1
fi
recover() {
    cp "$MARKET_BOT_BACKUP" config/robot.json
    if [[ "$MARKET_BOT_WAS_ACTIVE" == 1 ]]; then
        sudo systemctl start market-bot
    fi
    printf 'Setup failed; restored the previous voice configuration.\n' >&2
}
trap recover ERR
.venv/bin/python scripts/setup_motion.py --full-speaking-range
.venv/bin/python scripts/setup_voice.py --voice en_US-kusal-medium
if [[ "$MARKET_BOT_WAS_ACTIVE" == 1 ]]; then
    sudo systemctl start market-bot
fi
trap - ERR
printf 'Kusal and speaking gestures installed. Volume and cadence settings preserved.\n'
