#!/usr/bin/env python3
"""Diagnose why market-inertia upper-NO rows are not reaching early watch."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CANDIDATE_JSON = ANALYSIS_DIR / "weather_market_inertia_candidate_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_early_capture_gap_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_early_capture_gap_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_early_capture_gap_board.csv"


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


def safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        if value in (None, "", "—", "n/a"):
            return default
        return int(round(float(str(value).replace(",", "."))))
    except (TypeError, ValueError):
        return default


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return []


def capture_gap(row: Mapping[str, Any]) -> tuple[str, str, str]:
    permission = str(row.get("paper_permission") or "")
    timing = str(row.get("timing_label") or "")
    signal = str(row.get("preflip_signal_status") or "")
    gate = str(row.get("weather_brain_gate") or "")
    link = str(row.get("preflip_bucket_link_status") or "")
    bucket_gap = safe_int(row.get("bucket_gap_above_primary"), 999) or 999
    blocker_flags = as_list(row.get("blocker_flags"))

    if blocker_flags:
        return (
            "safety_or_source_first",
            "explicit_safety_flag",
            "do not tune capture until source/P0/P1 style flags clear",
        )
    if permission == "paper_blocked_after_fact_market_moved":
        return (
            "quote_seen_after_move",
            "after_fact_market_moved",
            "capture quote path earlier; current row is replay-only",
        )
    if timing == "late_hold":
        return (
            "timing_window_missed",
            "late_hold",
            "run market-inertia scan before late-hold cutoff for this ICAO/local date",
        )
    if signal == "cancelled":
        return (
            "signal_cancelled_before_watch",
            "cancelled_signal",
            "inspect whether cancellation is too early for cheap one-bucket upper-NO rows",
        )
    if bucket_gap > 2:
        return (
            "bucket_gap_too_wide",
            f"gap_{bucket_gap}",
            "keep as shape evidence; early watch should focus on one/two bucket gaps first",
        )
    if link not in {"candidate_aligned", "primary_fallback_aligned", "strategy_above_candidate"}:
        return (
            "candidate_alignment_gap",
            link or "missing_link_status",
            "repair candidate bucket alignment before treating row as early-watchable",
        )
    if gate == "strategy_contradicts_weather_brain":
        return (
            "brain_gate_too_strict_review",
            "strategy_contradicts_weather_brain",
            "review only after clean one-bucket examples accumulate; do not promote now",
        )
    return (
        "no_obvious_gap",
        "needs_manual_review",
        "inspect row manually; it may need additional fields for diagnosis",
    )


def gap_row(row: Mapping[str, Any]) -> dict[str, Any]:
    gap_class, reason, next_action = capture_gap(row)
    return {
        "gap_class": gap_class,
        "gap_reason": reason,
        "next_action": next_action,
        "outcome_class": row.get("outcome_class"),
        "lane": row.get("lane"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "truth_bucket": row.get("truth_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "paper_permission": row.get("paper_permission"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "read_only": True,
    }


def build_rows(candidate_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = [gap_row(row) for row in rows(candidate_payload)]
    order = {
        "quote_seen_after_move": 0,
        "timing_window_missed": 1,
        "signal_cancelled_before_watch": 2,
        "candidate_alignment_gap": 3,
        "bucket_gap_too_wide": 4,
        "brain_gate_too_strict_review": 5,
        "safety_or_source_first": 6,
        "no_obvious_gap": 7,
    }
    out.sort(key=lambda row: (order.get(str(row.get("gap_class")), 99), str(row.get("icao")), str(row.get("local_date"))))
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_class = Counter(str(row.get("gap_class")) for row in out_rows)
    by_reason = Counter(str(row.get("gap_reason")) for row in out_rows)
    by_icao_by_class: dict[str, Counter[str]] = defaultdict(Counter)
    for row in out_rows:
        by_icao_by_class[str(row.get("gap_class"))][str(row.get("icao"))] += 1
    top_icaos_by_class = {
        klass: [icao for icao, _ in counter.most_common(8)]
        for klass, counter in sorted(by_icao_by_class.items())
    }
    priority = "wait_for_candidates"
    if by_class["quote_seen_after_move"]:
        priority = "capture_quotes_before_after_fact_move"
    elif by_class["timing_window_missed"]:
        priority = "run_scan_before_late_hold"
    elif by_class["signal_cancelled_before_watch"]:
        priority = "review_cancelled_signal_timing"
    return {
        "rows": len(out_rows),
        "by_gap_class": dict(sorted(by_class.items())),
        "by_gap_reason": dict(by_reason.most_common(12)),
        "top_icaos_by_gap_class": top_icaos_by_class,
        "priority_fix": priority,
        "next_action": "fix the highest-count capture gap before changing strategy promotion rules",
    }


def build_payload(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    candidate_payload = read_json(candidate_json)
    out_rows = build_rows(candidate_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_early_capture_gap_board",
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
            "money_lane_counter_changed": False,
        },
        "source_paths": {"candidate_json": str(candidate_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Early Capture Gap Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only capture-gap diagnosis**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Priority fix: **{s.get('priority_fix')}**",
        f"- By gap class: `{s.get('by_gap_class')}`",
        f"- Top ICAOs by gap class: `{s.get('top_icaos_by_gap_class')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Gap | Reason | ICAO | Date | Strategy | Bucket | Primary | Timing | Signal | Permission |",
        "|---|---|---:|---:|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {gap} | {reason} | `{icao}` | {date} | {strategy} | {bucket} | {primary} | {timing} | {signal} | {permission} |".format(
                gap=row.get("gap_class"),
                reason=row.get("gap_reason"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                bucket=row.get("strategy_bucket"),
                primary=row.get("weather_primary_bucket"),
                timing=row.get("timing_label"),
                signal=row.get("preflip_signal_status"),
                permission=row.get("paper_permission"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "gap_class",
    "gap_reason",
    "next_action",
    "outcome_class",
    "lane",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "truth_bucket",
    "bucket_gap_above_primary",
    "entry_no_price",
    "paper_permission",
    "timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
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


def run_weather_market_inertia_early_capture_gap_board(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(candidate_json=candidate_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_early_capture_gap_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_early_capture_gap_board "
        f"rows={s.get('rows')} "
        f"priority_fix={s.get('priority_fix')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
