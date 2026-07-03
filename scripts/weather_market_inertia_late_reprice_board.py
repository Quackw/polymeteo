#!/usr/bin/env python3
"""Read-only board for one-bucket upper-NO rows caught after repricing.

These rows are the most useful no-entry repair lane: the strategy bucket is
only one bucket above the brain primary bucket, but the market NO price is
already too expensive. The board explains whether to improve earlier capture
timing, not whether to loosen gates.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_intel.liquidity_universe import group_for_icao  # noqa: E402
from scripts.weather_market_inertia_expensive_seed_board import (  # noqa: E402
    PAPER_JSON,
    build_rows as build_expensive_seed_rows,
    read_json,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_late_reprice_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_late_reprice_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_late_reprice_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def capture_lane(row: Mapping[str, Any]) -> str:
    gate = str(row.get("weather_brain_gate") or "")
    if str(row.get("paper_permission") or "") == "paper_blocked_after_fact_market_moved":
        return "pre_after_fact_capture"
    if str(row.get("paper_timing_label") or "") == "late_hold":
        return "pre_late_hold_capture"
    if gate == "weather_brain_runner_supported":
        return "runner_supported_capture_gap"
    return "manual_timing_review"


def priority(row: Mapping[str, Any]) -> int:
    price = float(row.get("seed_no_price") or 0.0)
    lane = capture_lane(row)
    gate = str(row.get("weather_brain_gate") or "")
    if lane == "pre_after_fact_capture" and gate == "weather_brain_runner_supported":
        return 0
    if lane == "pre_after_fact_capture":
        return 1
    if lane == "pre_late_hold_capture":
        return 2
    if price >= 0.95:
        return 3
    return 4


def late_reprice_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    if row.get("likely_cause") != "arrived_late_or_after_reprice":
        return None
    if int(row.get("bucket_gap_above_primary") or 999) != 1:
        return None
    icao = str(row.get("icao") or "").upper()
    group_name, kyiv_offset = group_for_icao(icao)
    return {
        **dict(row),
        "timezone_group": group_name,
        "kyiv_offset_hours": kyiv_offset,
        "capture_lane": capture_lane(row),
        "repair_priority": priority(row),
        "repair_action": "run fast_quote before after-fact or late-hold state for this timezone group",
        "read_only": True,
    }


def build_rows(paper_payload: Mapping[str, Any], generated_at_utc: str | None) -> list[dict[str, Any]]:
    expensive_rows = build_expensive_seed_rows(paper_payload, generated_at_utc)
    out = [item for row in expensive_rows if (item := late_reprice_row(row))]
    out.sort(
        key=lambda row: (
            int(row["repair_priority"]) if row.get("repair_priority") is not None else 99,
            str(row.get("timezone_group")),
            -float(row.get("seed_no_price") or 0.0),
            str(row.get("icao")),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_lane = Counter(str(row.get("capture_lane")) for row in out_rows)
    by_group = Counter(str(row.get("timezone_group")) for row in out_rows)
    by_gate = Counter(str(row.get("weather_brain_gate")) for row in out_rows)
    top = [
        {
            "icao": row.get("icao"),
            "local_date": row.get("local_date"),
            "seed_no_price": row.get("seed_no_price"),
            "capture_lane": row.get("capture_lane"),
            "timezone_group": row.get("timezone_group"),
        }
        for row in out_rows[:8]
    ]
    return {
        "rows": len(out_rows),
        "by_capture_lane": dict(by_lane.most_common(12)),
        "by_timezone_group": dict(by_group.most_common(12)),
        "by_weather_brain_gate": dict(by_gate.most_common(12)),
        "top_repair_rows": top,
        "next_action": "target fast_quote timing earlier for these timezone groups; do not loosen price or live gates",
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    out_rows = build_rows(paper_payload, generated)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_late_reprice_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "orders_sent_by_this_board": 0,
        },
        "source_paths": {"paper_json": str(paper_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Late Reprice Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only late/reprice diagnosis**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By capture lane: `{s.get('by_capture_lane')}`",
        f"- By timezone group: `{s.get('by_timezone_group')}`",
        f"- By weather-brain gate: `{s.get('by_weather_brain_gate')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Priority | Lane | Group | ICAO | Date | Bucket | Primary | NO | Gate |",
        "|---:|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('repair_priority')} | {row.get('capture_lane')} | {row.get('timezone_group')} | "
            f"`{row.get('icao')}` | {row.get('local_date')} | {row.get('strategy_bucket')} | "
            f"{row.get('weather_primary_bucket')} | {row.get('seed_no_price')} | {row.get('weather_brain_gate')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "repair_priority",
    "capture_lane",
    "repair_action",
    "timezone_group",
    "kyiv_offset_hours",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "seed_no_price",
    "timing_group",
    "likely_cause",
    "paper_permission",
    "paper_timing_label",
    "preflip_signal_status",
    "diagnostic_blocker_reason_group",
    "weather_brain_gate",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_late_reprice_board(
    *,
    paper_json: Path = PAPER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(paper_json=paper_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_late_reprice_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_late_reprice_board "
        f"rows={s.get('rows')} "
        f"lanes={s.get('by_capture_lane')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
