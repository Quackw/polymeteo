#!/usr/bin/env python3
"""Classify blocked winners from the weather market-inertia candidate board.

This board is diagnostic-only. It does not promote rows; it separates hidden
upper-NO winners into safety blocks, timing/after-fact artifacts, and rows that
may deserve future paper-research collection.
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
CANDIDATE_JSON = ANALYSIS_DIR / "weather_market_inertia_candidate_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_blocker_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_blocker_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_blocker_drilldown_board.csv"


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


def safe_int(value: Any, default: int | None = None) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else default


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return []


def classify_blocked_winner(row: Mapping[str, Any]) -> tuple[str, str, str]:
    permission = str(row.get("paper_permission") or "")
    gate = str(row.get("weather_brain_gate") or "")
    timing = str(row.get("timing_label") or "")
    signal_status = str(row.get("preflip_signal_status") or "")
    link_status = str(row.get("preflip_bucket_link_status") or "")
    blocker_flags = as_list(row.get("blocker_flags"))
    bucket_gap = safe_int(row.get("bucket_gap_above_primary"), 999) or 999
    truth_gap = safe_int(row.get("truth_gap_below_strategy"), 999) or 999

    if blocker_flags:
        return (
            "legitimate_safety_block",
            "explicit_safety_flag",
            "keep blocked until source/P0/P1/policy flags clear in upstream weather-brain boards",
        )
    if "quarantine" in permission:
        return (
            "legitimate_safety_block",
            "city_quarantine",
            "keep as research-only until city quarantine policy clears",
        )
    if permission == "paper_blocked_after_fact_market_moved":
        return (
            "timing_or_after_fact_artifact",
            "after_fact_market_moved",
            "use for replay learning; do not count as recoverable unless a fresh pre-move quote path is reconstructed",
        )
    if timing in {"late_hold", "too_late_entry"} or signal_status in {"cancelled", "not_active"} and bucket_gap > 2:
        return (
            "timing_or_after_fact_artifact",
            f"late_or_cancelled_gap_{bucket_gap}",
            "use as proof of market inertia shape, but require earlier entry-window capture before paper research",
        )
    if truth_gap == 1 and bucket_gap <= 2 and link_status in {"candidate_aligned", "primary_fallback_aligned", "strategy_above_candidate"}:
        return (
            "recoverable_edge_candidate",
            "one_bucket_lower_clean_alignment",
            "add to paper-research watch if future fresh quote/source/timing conditions are clean",
        )
    if truth_gap == 1 and bucket_gap <= 2 and gate in {"runner_visible_but_brain_uncertain", "profile_supports_upper_no_caution"}:
        return (
            "recoverable_edge_candidate",
            "one_bucket_lower_brain_watch",
            "review whether weather-brain uncertainty is too strict for cheap upper-NO paper collection",
        )
    return (
        "research_only_shape",
        "wide_gap_or_strategy_contradiction",
        "keep in shadow replay; useful pattern evidence but not a clean paper-research candidate",
    )


def drilldown_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    if str(row.get("outcome_class") or "") != "blocked_would_win":
        return None
    classification, reason, next_action = classify_blocked_winner(row)
    return {
        "classification": classification,
        "classification_reason": reason,
        "next_action": next_action,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "truth_bucket": row.get("truth_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "truth_gap_below_strategy": row.get("truth_gap_below_strategy"),
        "entry_no_price": row.get("entry_no_price"),
        "paper_permission": row.get("paper_permission"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "blocker_flags": row.get("blocker_flags") or [],
        "paper_case_history_key": row.get("paper_case_history_key"),
        "read_only": True,
    }


def build_rows(candidate_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = [drilldown for row in rows(candidate_payload) if (drilldown := drilldown_row(row))]
    order = {
        "recoverable_edge_candidate": 0,
        "timing_or_after_fact_artifact": 1,
        "legitimate_safety_block": 2,
        "research_only_shape": 3,
    }
    out.sort(
        key=lambda row: (
            order.get(str(row.get("classification")), 9),
            str(row.get("icao")),
            str(row.get("local_date")),
            str(row.get("strategy")),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]], candidate_payload: Mapping[str, Any]) -> dict[str, Any]:
    classes = Counter(str(row.get("classification")) for row in out_rows)
    reasons = Counter(str(row.get("classification_reason")) for row in out_rows)
    icaos = Counter(str(row.get("icao")) for row in out_rows if str(row.get("classification")) == "recoverable_edge_candidate")
    candidate_summary = candidate_payload.get("summary") if isinstance(candidate_payload.get("summary"), Mapping) else {}
    return {
        "blocked_would_win_rows": len(out_rows),
        "recoverable_edge_candidates": classes["recoverable_edge_candidate"],
        "timing_or_after_fact_artifacts": classes["timing_or_after_fact_artifact"],
        "legitimate_safety_blocks": classes["legitimate_safety_block"],
        "research_only_shapes": classes["research_only_shape"],
        "by_classification": dict(sorted(classes.items())),
        "by_classification_reason": dict(sorted(reasons.items())),
        "top_recoverable_icaos": [icao for icao, _ in icaos.most_common(10)],
        "candidate_board_rows": candidate_summary.get("rows"),
        "candidate_board_pending_truth_rows": candidate_summary.get("pending_truth_rows"),
        "next_action": "review recoverable candidates first; keep timing artifacts in shadow replay and safety blocks closed",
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
        "mode": "weather_market_inertia_blocker_drilldown_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows, candidate_payload),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "candidate_json": str(candidate_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Blocker Drilldown Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only blocker drilldown**. No promotion, no Telegram/live eligibility.",
        "",
        "## Summary",
        "",
        f"- Blocked would-win rows: **{summary.get('blocked_would_win_rows')}**",
        f"- Recoverable edge candidates: **{summary.get('recoverable_edge_candidates')}**",
        f"- Timing/after-fact artifacts: **{summary.get('timing_or_after_fact_artifacts')}**",
        f"- Legitimate safety blocks: **{summary.get('legitimate_safety_blocks')}**",
        f"- Research-only shapes: **{summary.get('research_only_shapes')}**",
        f"- Top recoverable ICAOs: `{summary.get('top_recoverable_icaos')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "| Class | Reason | ICAO | Date | Strategy | Bucket | Primary | Truth | NO entry | Permission |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {klass} | {reason} | `{icao}` | {date} | {strategy} | {bucket} | {primary} | {truth} | {price} | {permission} |".format(
                klass=row.get("classification"),
                reason=row.get("classification_reason"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                bucket=row.get("strategy_bucket"),
                primary=row.get("weather_primary_bucket"),
                truth=row.get("truth_bucket"),
                price=row.get("entry_no_price"),
                permission=row.get("paper_permission"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "classification",
    "classification_reason",
    "next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "truth_bucket",
    "bucket_gap_above_primary",
    "truth_gap_below_strategy",
    "entry_no_price",
    "paper_permission",
    "weather_brain_gate",
    "timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "paper_case_history_key",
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


def run_weather_market_inertia_blocker_drilldown_board(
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
    payload = run_weather_market_inertia_blocker_drilldown_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_blocker_drilldown_board "
        f"blocked_would_win={summary.get('blocked_would_win_rows')} "
        f"recoverable={summary.get('recoverable_edge_candidates')} "
        f"timing_artifacts={summary.get('timing_or_after_fact_artifacts')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
