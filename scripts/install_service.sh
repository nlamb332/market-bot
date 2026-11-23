#!/usr/bin/env bash
set -euo pipefail
MARKET_BOT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
MARKET_BOT_USER="$(id -un)"
if [[ "$MARKET_BOT_USER" == root ]]; then
    printf 'Run as the normal Pi user; this script invokes sudo for installation.\n' >&2
    exit 1
fi
if [[ "$MARKET_BOT_ROOT" == *' '* ]]; then
    printf 'Use a project path without spaces for the service.\n' >&2
    exit 1
fi
cd "$MARKET_BOT_ROOT"
.venv/bin/python -m market_bot --doctor
sudo alsactl store
MARKET_BOT_UNIT="$(mktemp)"
trap 'rm -f -- "$MARKET_BOT_UNIT"' EXIT
.venv/bin/python - "$MARKET_BOT_ROOT" "$MARKET_BOT_USER" "$MARKET_BOT_UNIT" <<'PY'
import pathlib
import sys
root, user, destination = sys.argv[1:]
template = (pathlib.Path(root) / 'deploy/market-bot.service.in').read_text()
pathlib.Path(destination).write_text(template.replace('@ROOT@', root).replace('@USER@', user))
PY
sudo install -m 644 "$MARKET_BOT_UNIT" /etc/systemd/system/market-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now market-bot.service
sudo systemctl status market-bot.service --no-pager
