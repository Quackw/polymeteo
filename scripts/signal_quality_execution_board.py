#!/usr/bin/env python3
"""Concrete execution board for pre-helicopter / forward-clean quality.

Read-only. Explains why current pre-helicopter candidates are not yet
forward-clean and what should be monitored next.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
OUTPUT_JSON = ANALYSIS_DIR / "signal_quality_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "signal_quality_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "signal_quality_execution_board.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def safe_int(value: Any) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("icao") or "").upper(), str(row.get("strategy") or ""), str(row.get("side") or "").upper())


def forward_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        out[pair_key(row)] = row
    return out


def unique_texts(values: list[Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def first_present(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", "—"):
            return value
    return None


def action_from_blockers(pre: Mapping[str, Any], forward: Mapping[str, Any] | None) -> tuple[str, str]:
    forward_status = str((forward or {}).get("status") or "")
    blockers = unique_texts(list(pre.get("blockers") or []) + list((forward or {}).get("blockers") or []))
    if forward_status == "forward_clean":
        return "forward_clean_candidate", "candidate is clean for paper-live rehearsal; still no auto-money permission"
    if any(item.startswith("source_not_ready") for item in blockers):
        return "repair_source_before_signal", "source/city layer must clear before this signal can count toward money"
    if any(item.startswith("after_fact_price") for item in blockers):
        return "too_late_after_fact", "use as training only; detector saw the move after repricing"
    if any(item.startswith("price_too_high") for item in blockers):
        return "price_too_high", "watch only; entry band is already too expensive"
    if any(item.startswith("ladder_shape_not_local") for item in blockers):
        return "ladder_shape_review", "keep collecting neighbor bucket shape; do not count as forward-clean yet"
    if any("price_low_but_not_lifting_yet" in item or "price_not_lifting_yet" in item for item in blockers):
        return "wait_for_lift_confirmation", "price is cheap but not moving yet; keep in paper watch"
    if str(pre.get("verdict") or "") == "pre_helicopter_rehearsal_candidate":
        return "paper_rehearsal_watch", "candidate can be tracked in rehearsal until blockers clear"
    return "blocked_or_learning_only", "keep for learning, not money"


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    forward_map = forward_by_pair(read_json(FORWARD_JSON))
    out_rows = []
    for pre in rows(read_json(PRE_JSON)):
        forward = forward_map.get(pair_key(pre))
        action, action_detail = action_from_blockers(pre, forward)
        blockers = unique_texts(list(pre.get("blockers") or []) + list((forward or {}).get("blockers") or []))
        current_price = first_present(
            pre.get("current_price"),
            pre.get("price"),
            pre.get("yes_price"),
            pre.get("no_price"),
            (forward or {}).get("current_price"),
            (forward or {}).get("price"),
        )
        out_rows.append(
            {
                "action": action,
                "action_detail": action_detail,
                "icao": pre.get("icao"),
                "city": pre.get("city"),
                "strategy": pre.get("strategy"),
                "side": pre.get("side"),
                "bucket": pre.get("bucket_c"),
                "score": pre.get("score"),
                "priority": pre.get("priority"),
                "verdict": pre.get("verdict"),
                "current_price": current_price,
                "recent_move": pre.get("recent_move"),
                "quote_age_minutes": pre.get("quote_age_minutes"),
                "forward_status": (forward or {}).get("status"),
                "blockers": blockers,
                "money_allowed_by_this_report": False,
            }
        )
    order = {
        "forward_clean_candidate": 0,
        "paper_rehearsal_watch": 1,
        "wait_for_lift_confirmation": 2,
        "ladder_shape_review": 3,
        "repair_source_before_signal": 4,
        "price_too_high": 5,
        "too_late_after_fact": 6,
        "blocked_or_learning_only": 7,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("action")), 9), -safe_int(row.get("score")), str(row.get("icao") or "")))
    by_action = Counter(str(row.get("action")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "signal_quality_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_action": dict(by_action),
            "forward_clean_candidates": by_action.get("forward_clean_candidate", 0),
            "paper_rehearsal_watch": by_action.get("paper_rehearsal_watch", 0),
            "top_watch": [
                {
                    "icao": row.get("icao"),
                    "action": row.get("action"),
                    "score": row.get("score"),
                    "price": row.get("current_price"),
                    "blockers": row.get("blockers"),
                }
                for row in out_rows[:6]
            ],
        },
        "rows": out_rows,
        "source_paths": {"pre_json": str(PRE_JSON), "forward_json": str(FORWARD_JSON)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Signal Quality Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By action: `{s.get('by_action')}`",
        "",
        "| Action | ICAO | Strategy | Side | Bucket | Score | Price | Forward | Blockers | Detail |",
        "|---|---:|---|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
            lines.append(
                "| {action} | `{icao}` | {strategy} | {side} | {bucket} | {score} | {price} | {forward} | {blockers} | {detail} |".format(
                    action=row.get("action"),
                    icao=row.get("icao"),
                    strategy=row.get("strategy"),
                    side=row.get("side"),
                    bucket=row.get("bucket"),
                    score=row.get("score"),
                    price=row.get("current_price"),
                    forward=row.get("forward_status") or "—",
                    blockers=blockers,
                    detail=row.get("action_detail"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["action", "icao", "city", "strategy", "side", "bucket", "score", "current_price", "forward_status", "blockers", "action_detail"]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
                writer.writerow(flat)


def run_signal_quality_execution_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_signal_quality_execution_board()
    s = payload["summary"]
    print(
        "signal_quality_execution_board "
        f"rows={s['rows']} forward_clean={s['forward_clean_candidates']} rehearsal={s['paper_rehearsal_watch']}"
    )


if __name__ == "__main__":
    main()
