#!/usr/bin/env bash
set -euo pipefail

# Watch-only upper-NO loop. It refreshes shadow/review/corridor artifacts but
# never enables live money and never sends Polymarket orders.

INTERVAL_SEC="${POLYMETEO_UPPER_NO_WATCH_INTERVAL_SEC:-300}"
LOG_PATH="${POLYMETEO_UPPER_NO_WATCH_LOG:-logs/thermal_core_upper_no_watch_only.log}"

mkdir -p "$(dirname "$LOG_PATH")"

run_step() {
  local label="$1"
  shift
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] step=${label} start" | tee -a "$LOG_PATH"
  "$@" 2>&1 | tee -a "$LOG_PATH"
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] step=${label} done" | tee -a "$LOG_PATH"
}

print_summary() {
  python3 - <<'PY' | tee -a "$LOG_PATH"
import json
from pathlib import Path

paths = {
    "executor": Path("reports/analysis/thermal_core_upper_no_early_executor.json"),
    "exit": Path("reports/analysis/thermal_core_upper_no_early_exit_monitor.json"),
    "entry_quality": Path("reports/analysis/thermal_core_upper_no_entry_quality_audit.json"),
    "review": Path("reports/analysis/thermal_core_upper_no_micro_live_review_package.json"),
    "corridor": Path("reports/analysis/thermal_core_upper_no_micro_live_corridor.json"),
}

def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

executor = load(paths["executor"])
exit_payload = load(paths["exit"])
entry = load(paths["entry_quality"])
review = load(paths["review"])
corridor = load(paths["corridor"])

current_rows = review.get("current_review_rows") or []
blocked = corridor.get("blocked_rows") or []
allowed = corridor.get("allowed_rows") or []
summary = {
    "generated_at_utc": review.get("generated_at_utc") or exit_payload.get("generated_at_utc"),
    "exit_summary": exit_payload.get("summary"),
    "entry_quality_candidate": entry.get("micro_live_candidate_summary"),
    "review_verdict": review.get("review_verdict"),
    "hard_blockers": review.get("hard_blockers"),
    "corridor_status": corridor.get("status"),
    "allowed_rows": len(allowed),
    "blocked_rows": len(blocked),
    "current_review_rows": len(current_rows),
    "real_money_enabled": bool(review.get("real_money_enabled") or corridor.get("real_money_enabled")),
    "real_polymarket_order_sent": bool(review.get("real_polymarket_order_sent") or exit_payload.get("real_polymarket_order_sent")),
    "live_flags_changed": bool(review.get("live_flags_changed") or exit_payload.get("live_flags_changed")),
    "candidate_preview": [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "label": row.get("label"),
            "bucket_c": row.get("bucket_c"),
            "no_price": row.get("candidate_no_price"),
            "gate": row.get("micro_live_corridor_gate"),
            "blockers": row.get("micro_live_corridor_blockers"),
        }
        for row in current_rows[:8]
    ],
}
print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
PY
}

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] upper_no_watch_only_loop start interval=${INTERVAL_SEC}s" | tee -a "$LOG_PATH"

while true; do
  export POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED=0
  run_step executor python3 scripts/thermal_core_upper_no_early_executor.py || true
  run_step exit_monitor python3 scripts/thermal_core_upper_no_early_exit_monitor.py || true
  run_step integrity python3 scripts/thermal_core_upper_no_shadow_integrity_audit.py || true
  run_step entry_quality python3 scripts/thermal_core_upper_no_entry_quality_audit.py || true
  run_step review_package python3 scripts/thermal_core_upper_no_micro_live_review_package.py || true
  run_step corridor python3 scripts/thermal_core_upper_no_micro_live_corridor.py || true
  print_summary
  sleep "$INTERVAL_SEC"
done
