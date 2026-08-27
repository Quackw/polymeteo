#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
CAL = Path(os.environ.get("WEATHER_HUNT_CAL_ROOT", "/Users/mac/Documents/Codex/2026-06-19/conformal-tail-calibrator"))
OUT = ROOT / "outputs"

CALIBRATOR = CAL / "outputs/conformal_tail_calibrator_min.py"
FRESH_PAIR = CAL / "outputs/fresh_pair_candidates.csv"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"
FORECAST_HISTORY = PM / "data/parallel_consensus_forecast_history.jsonl"
ERROR_MEMORY_DIR = PM / "reports/analysis"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def count_csv_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def age_minutes(path: Path) -> float | None:
    if not path.exists():
        return None
    return round((datetime.now(timezone.utc).timestamp() - path.stat().st_mtime) / 60.0, 1)


def write_report(payload: dict[str, Any]) -> None:
    run_date = datetime.now().astimezone().date().isoformat()
    report_json = OUT / f"weather_fresh_pair_refresh_{run_date}.json"
    report_md = OUT / f"weather_fresh_pair_refresh_{run_date}.md"
    report_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        f"# Fresh Pair Refresh - {run_date}",
        "",
        f"- status: `{payload.get('status')}`",
        f"- generated UTC: `{payload.get('generated_at_utc')}`",
        f"- rows before: `{payload.get('rows_before')}`",
        f"- rows after: `{payload.get('rows_after')}`",
        f"- age after min: `{payload.get('age_after_min')}`",
        f"- duration sec: `{payload.get('duration_sec')}`",
        f"- file: `{FRESH_PAIR}`",
    ]
    if payload.get("error"):
        lines.extend(["", "## Error", "", str(payload["error"])])
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    started = time.monotonic()
    rows_before = count_csv_rows(FRESH_PAIR)
    missing = [str(path) for path in [CALIBRATOR, QUOTE_CACHE, FORECAST_HISTORY, ERROR_MEMORY_DIR] if not path.exists()]
    if missing:
        payload = {
            "schema_version": 1,
            "generated_at_utc": now_utc(),
            "status": "error",
            "error": "missing inputs: " + ", ".join(missing),
            "rows_before": rows_before,
            "rows_after": rows_before,
            "age_after_min": age_minutes(FRESH_PAIR),
            "duration_sec": round(time.monotonic() - started, 3),
        }
        write_report(payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2

    completed = subprocess.run(
        [
            sys.executable,
            str(CALIBRATOR),
            "--quote-cache-scan",
            str(QUOTE_CACHE),
            str(FORECAST_HISTORY),
            str(ERROR_MEMORY_DIR),
        ],
        cwd=str(CAL),
        text=True,
        capture_output=True,
        check=False,
        timeout=120,
    )
    rows_after = count_csv_rows(FRESH_PAIR)
    status = "ok" if completed.returncode == 0 and rows_after >= 50 else "error"
    payload = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "status": status,
        "returncode": completed.returncode,
        "rows_before": rows_before,
        "rows_after": rows_after,
        "age_after_min": age_minutes(FRESH_PAIR),
        "duration_sec": round(time.monotonic() - started, 3),
        "stdout_tail": completed.stdout[-1200:],
        "stderr_tail": completed.stderr[-1200:],
    }
    if status != "ok":
        payload["error"] = "fresh pair refresh failed or produced too few rows"
    write_report(payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if status == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
