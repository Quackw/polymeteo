#!/usr/bin/env python3
"""Drill into ladder/lift blockers for current pre-helicopter signals.

Read-only. This board explains whether a blocked signal was blocked fairly
because it was late/expensive, or whether a cheap/lifting bucket deserves
filter review before the first manual micro package.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
MONEY_BLOCKER_JSON = ANALYSIS_DIR / "money_blocker_audit_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "ladder_lift_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "ladder_lift_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "ladder_lift_drilldown_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def bucket_of(row: Mapping[str, Any]) -> float | None:
    bucket = safe_float(row.get("bucket_c") or row.get("bucket") or row.get("sample_bucket_c"))
    return round(bucket, 6) if bucket is not None else None


def key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def index_rows(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    return {key(row): row for row in rows(payload) if key(row)[0] and key(row)[1] and key(row)[2]}


def row_price(row: Mapping[str, Any]) -> float | None:
    return safe_float(row.get("current_price") or row.get("price") or row.get("entry_price_used"))


def row_move(row: Mapping[str, Any]) -> float | None:
    return safe_float(row.get("recent_move") or row.get("move_from_entry_to_max") or row.get("move"))


def classify(row: Mapping[str, Any], money_row: Mapping[str, Any] | None, forward_row: Mapping[str, Any] | None) -> tuple[str, str, str]:
    blockers = listify(row.get("blockers"))
    blockers += [f"money:{item}" for item in listify((money_row or {}).get("blockers"))[:8]]
    blockers += [f"forward:{item}" for item in listify((forward_row or {}).get("blockers"))[:8]]
    price = row_price(row)
    move = row_move(row)
    low_price = price is not None and price <= 0.30
    lifting = move is not None and move >= 0.05
    blocker_text = " | ".join(blockers).lower()
    if any(token in blocker_text for token in ("after_fact", "winner_neighbor_afterfact")):
        return "fair_block_late_price", "respect_hard_blocker", "price already late or after-fact"
    if "price_too_high" in blocker_text:
        return "fair_block_entry_too_high", "wait_for_cheaper_forward_clean_entry", "forward move exists, but entry price is above money corridor"
    if any(token in blocker_text for token in ("source_not_ready:d", "source_grade:d", "weak_source_grade_d")):
        return "fair_block_source_repair", "repair_source_before_ladder", "source grade D blocks money before ladder/lift review"
    if "historical_pair_blocked_for_money" in blocker_text and low_price and lifting:
        return "review_too_strict_history", "review_history_blocker", "cheap bucket is lifting but historical pair blocks money"
    if "ladder_shape_not_local" in blocker_text and (low_price or lifting):
        return "review_too_strict_ladder", "drill_ladder_shape", "ladder blocks a cheap/lifting bucket"
    if "price_low_but_not_lifting_yet" in blocker_text and low_price:
        return "watch_for_lift_confirmation", "keep_pre_lift_watch", "cheap bucket exists, but lift is not confirmed"
    if lifting and low_price:
        return "candidate_needs_core_strategy_review", "review_core_strategy_link", "cheap and lifting but blocked outside hard price/source rules"
    return "fair_block_no_lift", "wait_or_learn", "no clean low-price lift yet"


def build_payload(
    *,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    money_blocker_json: Path = MONEY_BLOCKER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    pre_payload = read_json(pre_helicopter_json)
    forward_payload = read_json(forward_monitor_json)
    money_payload = read_json(money_blocker_json)
    forward_index = index_rows(forward_payload)
    money_index = index_rows(money_payload)

    out_rows: list[dict[str, Any]] = []
    for row in rows(pre_payload):
        forward = forward_index.get(key(row))
        money = money_index.get(key(row))
        bucket = bucket_of(row)
        price = row_price(row)
        move = row_move(row)
        status, next_repair, reason = classify(row, money, forward)
        out_rows.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": bucket,
                "current_price": price,
                "recent_move": move,
                "recent_price_path": row.get("recent_price_path"),
                "ladder_target_price": row.get("ladder_target_price"),
                "ladder_max_neighbor_price": row.get("ladder_max_neighbor_price"),
                "ladder_min_neighbor_price": row.get("ladder_min_neighbor_price"),
                "ladder_neighbors": row.get("ladder_neighbors"),
                "pre_verdict": row.get("verdict"),
                "pre_priority": row.get("priority"),
                "pre_score": row.get("score"),
                "source_grade": row.get("source_grade"),
                "blockers": listify(row.get("blockers")),
                "forward_status": (forward or {}).get("monitor_status"),
                "money_status": (money or {}).get("money_status"),
                "near_money_score": (money or {}).get("near_money_score"),
                "drilldown_status": status,
                "next_repair": next_repair,
                "reason": reason,
                "read_only": True,
                "money_allowed_by_this_report": False,
                "real_orders_sent": 0,
            }
        )
    order = {
        "review_too_strict_ladder": 0,
        "review_too_strict_history": 1,
        "candidate_needs_core_strategy_review": 2,
        "watch_for_lift_confirmation": 3,
        "fair_block_source_repair": 4,
        "fair_block_late_price": 5,
        "fair_block_no_lift": 6,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("drilldown_status")), 99), -(safe_float(row.get("recent_move"), 0.0) or 0.0)))
    by_status = Counter(str(row.get("drilldown_status")) for row in out_rows)
    review = [row for row in out_rows if str(row.get("drilldown_status")).startswith("review_")]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "ladder_lift_drilldown_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_drilldown_status": dict(by_status),
            "review_too_strict": len(review),
            "top_review": [
                {
                    "icao": row.get("icao"),
                    "bucket": row.get("bucket"),
                    "side": row.get("side"),
                    "price": row.get("current_price"),
                    "move": row.get("recent_move"),
                    "status": row.get("drilldown_status"),
                    "next_repair": row.get("next_repair"),
                }
                for row in review[:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "pre_helicopter_json": str(pre_helicopter_json),
            "forward_monitor_json": str(forward_monitor_json),
            "money_blocker_json": str(money_blocker_json),
        },
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Ladder Lift Drilldown Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only drilldown for blocked pre-helicopter rows. No orders, no live flags, no risk changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_drilldown_status')}`",
        f"- Review too strict: **{summary.get('review_too_strict')}**",
        "",
        "| Status | ICAO | City | Side | Bucket | Price | Move | Score | Blockers | Next |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(listify(row.get("blockers"))[:4])
        lines.append(
            f"| {row.get('drilldown_status')} | `{row.get('icao')}` | {row.get('city') or ''} | {row.get('side')} | {row.get('bucket')} | {row.get('current_price')} | {row.get('recent_move')} | {row.get('pre_score')} | {blockers} | {row.get('next_repair')} |"
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "drilldown_status",
    "next_repair",
    "reason",
    "icao",
    "city",
    "strategy",
    "side",
    "bucket",
    "current_price",
    "recent_move",
    "pre_verdict",
    "pre_priority",
    "pre_score",
    "source_grade",
    "blockers",
    "ladder_target_price",
    "ladder_max_neighbor_price",
    "ladder_min_neighbor_price",
    "forward_status",
    "money_status",
    "near_money_score",
    "money_allowed_by_this_report",
]


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            flat = dict(row)
            flat["blockers"] = json.dumps(row.get("blockers") or [], ensure_ascii=False)
            writer.writerow(flat)


def run_ladder_lift_drilldown_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> None:
    payload = run_ladder_lift_drilldown_board()
    summary = payload["summary"]
    print(
        "ladder_lift_drilldown_board "
        f"rows={summary['rows']} "
        f"review_too_strict={summary['review_too_strict']}"
    )


if __name__ == "__main__":
    main()
