#!/usr/bin/env python3
"""Read-only observer for the strict paper entry window.

This script does not send Telegram messages, place orders, change risk, or
toggle live flags. It only summarizes existing weather-brain reports so the
operator can see when the next strict paper window becomes actionable.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
PARALLEL_JSON = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.json"
GO_NO_GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_window_observer.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_window_observer.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    items = payload.get("rows")
    return [row for row in items if isinstance(row, Mapping)] if isinstance(items, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    item = payload.get("summary")
    return item if isinstance(item, Mapping) else {}


def compact_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in (
            "icao",
            "city",
            "local_date",
            "strategy",
            "side",
            "strategy_bucket",
            "entry_window_open_now",
            "timing_allowed_now",
            "effective_flow_blocker_class",
            "price_context_repair_class",
            "timing_masked_repair_class",
            "effective_next_action",
            "telegram_auto_send_allowed_by_this_board",
            "strict_paper_signal_candidate",
        )
        if row.get(key) not in (None, "", [], {})
    }


def build_payload() -> dict[str, Any]:
    strict = read_json(STRICT_JSON)
    parallel = read_json(PARALLEL_JSON)
    go_no_go = read_json(GO_NO_GO_JSON)
    strict_rows = rows(strict)
    strict_summary = summary(strict)
    parallel_summary = summary(parallel)
    go_summary = summary(go_no_go)

    candidates = [row for row in strict_rows if bool(row.get("strict_paper_signal_candidate"))]
    entry_window_rows = [
        row
        for row in strict_rows
        if bool(row.get("entry_window_open_now")) or bool(row.get("timing_allowed_now"))
    ]
    active_entry_rows = [
        row
        for row in entry_window_rows
        if str(row.get("effective_flow_blocker_class") or "")
        not in {"timing", "historical_local_date"}
    ]
    timing_masked_rows = [
        row for row in strict_rows if str(row.get("timing_masked_repair_class") or "").strip()
    ]

    if candidates:
        status = "strict_candidate_seen"
        next_action = "inspect strict paper candidate before any Telegram or live action"
    elif active_entry_rows:
        status = "entry_window_open_but_blocked"
        next_action = str(active_entry_rows[0].get("effective_next_action") or strict_summary.get("next_action") or "")
    elif timing_masked_rows:
        status = "waiting_for_entry_window"
        next_action = str(strict_summary.get("next_action") or "")
    else:
        status = "no_current_strict_window"
        next_action = str(strict_summary.get("next_action") or go_summary.get("next_action") or "")

    payload = {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_window_observer",
        "read_only": True,
        "paper_only": True,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "orders_sent": 0,
        "telegram_sent": 0,
        "status": status,
        "next_action": next_action,
        "strict_paper_signal_candidates": len(candidates),
        "entry_window_rows": len(entry_window_rows),
        "active_entry_rows": len(active_entry_rows),
        "timing_masked_rows": len(timing_masked_rows),
        "candidate_icaos": sorted({str(row.get("icao") or "").upper() for row in candidates if row.get("icao")}),
        "entry_window_icaos": sorted({str(row.get("icao") or "").upper() for row in entry_window_rows if row.get("icao")}),
        "timing_masked_icaos": sorted({str(row.get("icao") or "").upper() for row in timing_masked_rows if row.get("icao")}),
        "top_candidates": [compact_row(row) for row in candidates[:10]],
        "top_entry_window_rows": [compact_row(row) for row in active_entry_rows[:10]],
        "top_timing_masked_rows": [compact_row(row) for row in timing_masked_rows[:10]],
        "go_no_go_verdict": go_summary.get("go_no_go_verdict") or go_no_go.get("go_no_go_verdict"),
        "go_no_go_next_action": go_summary.get("next_action") or go_no_go.get("next_action"),
        "parallel_operational_phase": parallel_summary.get("operational_phase"),
        "parallel_operator_checkpoint": parallel_summary.get("operator_checkpoint"),
        "source_paths": {
            "strict": str(STRICT_JSON),
            "parallel": str(PARALLEL_JSON),
            "go_no_go": str(GO_NO_GO_JSON),
        },
    }
    return payload


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# Strict Window Observer",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Status: **{payload.get('status')}**",
        f"- Strict candidates: **{payload.get('strict_paper_signal_candidates')}**",
        f"- Entry-window rows: **{payload.get('entry_window_rows')}**",
        f"- Timing-masked rows: **{payload.get('timing_masked_rows')}**",
        f"- Next action: {payload.get('next_action')}",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes.",
    ]
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    print(
        "weather_brain_strict_window_observer "
        f"status={payload['status']} candidates={payload['strict_paper_signal_candidates']} "
        f"entry_rows={payload['entry_window_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
