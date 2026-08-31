#!/bin/zsh
# ARCH_TAG: deploy
# ARCH_ROLE: minimal deployment smoke gate for local/staging/server checks.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${POLYMETEO_PYTHON_BIN:-python3}"
PYCACHE_DIR="${PYTHONPYCACHEPREFIX:-/tmp/polymeteo_pycache}"

cd "$ROOT_DIR"
export PYTHONPYCACHEPREFIX="$PYCACHE_DIR"

echo "[deploy-smoke] root: $ROOT_DIR"
echo "[deploy-smoke] python: $PYTHON_BIN"

if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "[deploy-smoke] ERROR: .env is tracked by git. Stop before deploy."
  exit 1
fi

git diff --check

"$PYTHON_BIN" -m compileall -q \
  core \
  forecast \
  evidence \
  trading/project_auto_paper_executor.py \
  trading/project_auto_trading_bot.py \
  monitoring/project_dry_run_recorder.py \
  trading/project_micro_live_entries.py \
  trading/project_polymarket_live_executor.py \
  trading/project_trade_tickets.py \
  scripts/polymeteo_2_0_auto_paper_executor.py \
  scripts/polymeteo_2_0_auto_trading_bot.py \
  scripts/polymeteo_2_0_intraday_auto_paper.py \
  scripts/polymeteo_2_0_live_readiness.py \
  scripts/polymeteo_2_0_strategy_risk_nightly.py

"$PYTHON_BIN" -m pytest -p no:cacheprovider \
  tests/test_polymarket_live_executor.py \
  tests/test_auto_trading_bot.py \
  tests/test_auto_paper_executor.py \
  tests/test_trade_tickets.py \
  tests/test_strategy_risk_layer.py \
  tests/test_trading_integration.py \
  tests/test_polymarket_client.py

"$PYTHON_BIN" scripts/polymeteo_2_0_live_readiness.py || {
  echo "[deploy-smoke] live readiness reported not-ready. This is allowed before secrets/SDK are installed."
}

echo "[deploy-smoke] OK"
