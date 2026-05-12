#!/usr/bin/env bash
set -euo pipefail

REMOTE="${1:-root@159.65.19.209}"
REMOTE_DIR="${REMOTE_DIR:-/opt/polymeteo}"
BRANCH="${BRANCH:-codex/deployment-cleanup}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519}"
SSH_OPTS=(
  -i "$SSH_KEY"
  -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=15
  -o ServerAliveInterval=30
  -o ServerAliveCountMax=4
)
RSYNC_RSH="ssh ${SSH_OPTS[*]}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "[parity] local root: $ROOT_DIR"
echo "[parity] remote: $REMOTE:$REMOTE_DIR"
echo "[parity] branch: $BRANCH"

ssh "${SSH_OPTS[@]}" "$REMOTE" "mkdir -p '$REMOTE_DIR' '$REMOTE_DIR/data' '$REMOTE_DIR/reports' '$REMOTE_DIR/runtime' '$REMOTE_DIR/logs'"

echo "[parity] ensuring rsync on server..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "command -v rsync >/dev/null 2>&1 || (apt-get update && apt-get install -y rsync)"

echo "[parity] syncing code from GitHub on server..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "cd '$REMOTE_DIR' && git fetch origin && git checkout '$BRANCH' && git pull --ff-only origin '$BRANCH'"

echo "[parity] syncing local data/ (keeps server-only new files; does not copy secrets)..."
rsync -az --update --progress --stats \
  -e "$RSYNC_RSH" \
  --exclude '.DS_Store' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude '*.pyc' \
  "$ROOT_DIR/data/" "$REMOTE:$REMOTE_DIR/data/"

echo "[parity] syncing reports/ (analysis memory and scoreboards)..."
rsync -az --update --progress --stats \
  -e "$RSYNC_RSH" \
  --exclude '.DS_Store' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  "$ROOT_DIR/reports/" "$REMOTE:$REMOTE_DIR/reports/"

echo "[parity] syncing safe runtime state (not pid/locks/telegram offsets/healthcheck/log streams)..."
rsync -az --update --progress --stats \
  -e "$RSYNC_RSH" \
  --include '*/' \
  --include '*.json' \
  --include '*.csv' \
  --include '*.md' \
  --exclude 'polymeteo_healthcheck.txt' \
  --exclude 'polymeteo.pid' \
  --exclude '*.pid' \
  --exclude '*.lock' \
  --exclude 'telegram_offset.txt' \
  --exclude 'polymeteo_minute_*.jsonl' \
  --exclude '_automation_*.log' \
  --exclude '*' \
  "$ROOT_DIR/runtime/" "$REMOTE:$REMOTE_DIR/runtime/"

echo "[parity] applying safe server env defaults without touching secrets..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "cd '$REMOTE_DIR' && touch .env && \
python3 - <<'PY'
from pathlib import Path

path = Path('.env')
lines = path.read_text(encoding='utf-8').splitlines()
updates = {
    'POLYMETEO_USER_TIMEZONE': 'Europe/Kyiv',
    'POLYMETEO_PWS_ENABLED': 'false',
    'POLYMETEO_AUTO_BOT_MODE': 'paper',
    'POLYMETEO_LIVE_TRADING_ENABLED': 'false',
}
seen = set()
out = []
for line in lines:
    if not line.strip() or line.lstrip().startswith('#') or '=' not in line:
        out.append(line)
        continue
    key = line.split('=', 1)[0].strip()
    if key in updates:
        out.append(f'{key}={updates[key]}')
        seen.add(key)
    else:
        out.append(line)
for key, value in updates.items():
    if key not in seen:
        out.append(f'{key}={value}')
path.write_text('\\n'.join(out).rstrip() + '\\n', encoding='utf-8')
PY"

echo "[parity] installing requirements and pytest on server..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "cd '$REMOTE_DIR' && . .venv/bin/activate && python -m pip install -r requirements.txt pytest >/tmp/polymeteo_pip_install.log"

echo "[parity] running deploy smoke on server..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "cd '$REMOTE_DIR' && . .venv/bin/activate && bash scripts/polymeteo_deploy_smoke.sh"

echo "[parity] restarting service and waiting for first cycle..."
ssh "${SSH_OPTS[@]}" "$REMOTE" "systemctl restart polymeteo && sleep 90 && cat '$REMOTE_DIR/runtime/polymeteo_healthcheck.txt' && systemctl status polymeteo --no-pager -l | sed -n '1,18p'"

echo "[parity] done"
