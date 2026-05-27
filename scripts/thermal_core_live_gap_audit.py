#!/usr/bin/env python3
"""Explain the gap between degraded/shadow rows and live thermal-core trades.

Read-only operator audit. It does not place orders and does not change live
flags. The report answers two questions:

1. Which degraded cities block live readiness and why?
2. Which shadow-pass candidates are closest to live, and what exactly stops them?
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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402

REPORT_DIR = BASE_DIR / "reports" / "analysis"
STABILIZATION_JSON = REPORT_DIR / "stabilization_day_audit.json"
SOURCE_JSON = REPORT_DIR / "source_response_integrity_audit.json"
CORRIDOR_JSON = REPORT_DIR / "thermal_core_live_corridor.json"
BLOCKER_JSON = REPORT_DIR / "thermal_core_blocker_audit.json"
NEAR_DEAL_JSON = REPORT_DIR / "thermal_core_near_deal_watch.json"
STRATEGY_PROMOTION_JSON = REPORT_DIR / "thermal_core_strategy_promotion_audit.json"

OUTPUT_JSON = REPORT_DIR / "thermal_core_live_gap_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_live_gap_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_live_gap_audit.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def report_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").split("|") if item}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def price_for(row: Mapping[str, Any]) -> float | None:
    return safe_float(or_none(row.get("thermal_core_corridor_price"), row.get("fresh_no_price"), row.get("fresh_yes_price"), row.get("price")))


def or_none(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", "n/a", "—"):
            return value
    return None


def blocker_axis(row: Mapping[str, Any]) -> str:
    label = str(row.get("thermal_core_label") or "")
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    timing = str(row.get("opportunity_timing") or "")
    model_gate = str(row.get("model_spread_gate_status") or "")

    if any(item.startswith("missing_side_token_id") for item in blockers):
        return "token"
    if any(item.startswith(("missing_side_price", "quote_not_ok")) for item in blockers):
        return "quote"
    if any("source_conflict" in item or "actual_temp_stale" in item for item in blockers):
        return "source"
    if model_gate == "block" or any(item.startswith("model_spread_too_wide") for item in blockers):
        return "model_spread"
    if any(
        item.startswith(("no_price_above_live_cap", "pre_peak_no_price_above_shadow_cap", "price_below_tick"))
        for item in blockers
    ):
        return "price"
    if timing in {"missed_repricing_too_late", "too_expensive_now"}:
        return "price"
    if any(item.startswith(("post_peak_too_early", "active_window_too_early", "post_peak_stall_too_short")) for item in blockers):
        return "window"
    if label in {"confirmed_bucket_lag", "yes_ladder_hot", "fast_warm_breakout", "pre_peak_stall_upper_NO"}:
        return "strategy_promotion"
    if any("shadow_only" in item for item in blockers):
        return "strategy_promotion"
    return "unknown"


def action_for_shadow(row: Mapping[str, Any], axis: str) -> str:
    label = str(row.get("thermal_core_label") or "")
    if axis == "token":
        return "fix token-id bridge before live"
    if axis == "quote":
        return "restore current quote coverage before live"
    if axis == "source":
        return "keep blocked until actual/source freshness clears"
    if axis == "model_spread":
        return "keep shadow until ensemble spread tightens"
    if axis == "price":
        return "do not chase; improve earlier detection"
    if axis == "window":
        return "wait for active thermal window"
    if label == "confirmed_bucket_lag":
        return "shadow only until repricing/exit proof exists"
    if label == "yes_ladder_hot":
        return "shadow only until YES-LP exit monitor proves targets/stops"
    if label == "pre_peak_stall_upper_NO":
        return "collect closeout; this is the next earlier-entry live candidate"
    if label == "fast_warm_breakout":
        return "needs touch-exit mechanics before live"
    return "inspect manually"


def action_for_degraded(row: Mapping[str, Any]) -> str:
    reasons = split_flags(row.get("reasons"))
    if "source_conflict" in reasons:
        return "clear hard source conflict for repeated cycles"
    if "medium_source_grade_C" in reasons:
        return "improve source grade or collect advisory evidence"
    if "actual_bucket_not_scanned" in reasons:
        return "scan actual bucket before live"
    if "no_quote_or_open_child_market_coverage" in reasons:
        return "restore quote/topology coverage"
    return "keep shadow until city returns to warning/ok"


def degraded_rows(stabilization_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in stabilization_rows:
        if row.get("status") != "degraded":
            continue
        reasons = split_flags(row.get("reasons"))
        rows.append(
            {
                "row_type": "degraded_city",
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "status": row.get("status"),
                "primary_axis": "source" if "source_conflict" in reasons or "medium_source_grade_C" in reasons else "unknown",
                "candidate_labels": row.get("candidate_labels") or "",
                "quote_rows": row.get("quote_rows"),
                "shadow_rows": row.get("shadow_rows"),
                "live_pass_rows": row.get("live_pass_rows"),
                "actual_bucket": row.get("actual_bucket"),
                "actual_bucket_scanned": row.get("actual_bucket_scanned"),
                "reasons": row.get("reasons") or "",
                "price": None,
                "score": None,
                "action": action_for_degraded(row),
            }
        )
    return rows


def shadow_candidate_rows(corridor_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in corridor_rows:
        if row.get("thermal_core_corridor_decision") != "pass_shadow_corridor":
            continue
        axis = blocker_axis(row)
        rows.append(
            {
                "row_type": "shadow_candidate",
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "status": "shadow_pass_not_live",
                "primary_axis": axis,
                "thermal_core_label": row.get("thermal_core_label"),
                "side": str(row.get("side") or "").upper(),
                "bucket_c": row.get("bucket_c"),
                "price": price_for(row),
                "score": row.get("thermal_core_corridor_score") or row.get("thermal_core_live_review_score"),
                "model_spread_gate_status": row.get("model_spread_gate_status"),
                "opportunity_timing": row.get("opportunity_timing"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "blockers": "|".join(str(item) for item in (row.get("thermal_core_corridor_blockers") or [])),
                "reasons": row.get("thermal_core_corridor_reason") or "",
                "action": action_for_shadow(row, axis),
            }
        )
    rows.sort(
        key=lambda item: (
            str(item.get("primary_axis") or ""),
            str(item.get("thermal_core_label") or ""),
            float(item.get("price") if item.get("price") is not None else 99.0),
        )
    )
    return rows


def build_payload(
    *,
    stabilization_json: Path = STABILIZATION_JSON,
    source_json: Path = SOURCE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    blocker_json: Path = BLOCKER_JSON,
    near_deal_json: Path = NEAR_DEAL_JSON,
    strategy_promotion_json: Path = STRATEGY_PROMOTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    stabilization = read_json(stabilization_json, {})
    source = read_json(source_json, {})
    corridor = read_json(corridor_json, {})
    blocker = read_json(blocker_json, {})
    near_deal = read_json(near_deal_json, {})
    strategy_promotion = read_json(strategy_promotion_json, {})

    degraded = degraded_rows(report_rows(stabilization))
    shadow = shadow_candidate_rows(report_rows(corridor))
    all_rows = degraded + shadow
    axis_counts = Counter(str(row.get("primary_axis") or "unknown") for row in all_rows)
    label_counts = Counter(str(row.get("thermal_core_label") or row.get("candidate_labels") or "none") for row in shadow)
    action_counts = Counter(str(row.get("action") or "unknown") for row in all_rows)
    source_summary = source.get("summary") if isinstance(source.get("summary"), Mapping) else {}
    corridor_summary = corridor.get("summary") if isinstance(corridor.get("summary"), Mapping) else {}
    blocker_summary = blocker.get("summary") if isinstance(blocker.get("summary"), Mapping) else {}
    near_summary = near_deal.get("summary") if isinstance(near_deal.get("summary"), Mapping) else {}
    promotion_summary = (
        strategy_promotion.get("summary") if isinstance(strategy_promotion.get("summary"), Mapping) else {}
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_live_gap_read_only",
        "read_only": True,
        "source_paths": {
            "stabilization_day_audit": str(stabilization_json),
            "source_response_integrity_audit": str(source_json),
            "thermal_core_live_corridor": str(corridor_json),
            "thermal_core_blocker_audit": str(blocker_json),
            "thermal_core_near_deal_watch": str(near_deal_json),
            "thermal_core_strategy_promotion_audit": str(strategy_promotion_json),
        },
        "summary": {
            "degraded_cities": len(degraded),
            "shadow_candidates": len(shadow),
            "live_pass": corridor_summary.get("pass_live_corridor", 0),
            "near_deal_cards": near_summary.get("cards", 0),
            "source_actual_bucket_not_scanned": source_summary.get("actual_bucket_not_scanned", 0),
            "corridor_shadow_pass": corridor_summary.get("pass_shadow_corridor", 0),
            "corridor_too_expensive_now": corridor_summary.get("too_expensive_now", 0),
            "corridor_missed_repricing_too_late": corridor_summary.get("missed_repricing_too_late", 0),
            "blocker_next_focus": blocker_summary.get("next_focus", []),
            "strategy_promotion_eligible": promotion_summary.get("eligible_for_operator_live_review", 0),
            "strategy_promotion_verdicts": promotion_summary.get("verdict_counts", {}),
            "strategy_next_focus": promotion_summary.get("next_operator_focus", []),
            "by_axis": dict(axis_counts),
            "shadow_by_label": dict(label_counts),
            "by_action": dict(action_counts),
        },
        "degraded_rows": degraded,
        "shadow_rows": shadow,
        "rows": all_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "row_type",
        "icao",
        "city",
        "status",
        "primary_axis",
        "thermal_core_label",
        "side",
        "bucket_c",
        "price",
        "score",
        "candidate_labels",
        "quote_rows",
        "shadow_rows",
        "live_pass_rows",
        "actual_bucket",
        "actual_bucket_scanned",
        "model_spread_gate_status",
        "opportunity_timing",
        "blockers",
        "reasons",
        "action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Live Gap Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only report. No orders, no live flag changes.",
        "",
        "## Summary",
        "",
        f"- Degraded cities: **{summary.get('degraded_cities')}**",
        f"- Shadow candidates not live: **{summary.get('shadow_candidates')}**",
        f"- Live pass: **{summary.get('live_pass')}**",
        f"- Near-deal cards: **{summary.get('near_deal_cards')}**",
        f"- Source actual bucket not scanned: **{summary.get('source_actual_bucket_not_scanned')}**",
        f"- Strategy promotion eligible: **{summary.get('strategy_promotion_eligible')}**",
        f"- Strategy promotion verdicts: `{summary.get('strategy_promotion_verdicts')}`",
        f"- Gap axes: `{summary.get('by_axis')}`",
        f"- Shadow labels: `{summary.get('shadow_by_label')}`",
        "",
        "## Degraded Cities",
        "",
        "| City | Axis | Labels | Quote rows | Actual | Reasons | Action |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("degraded_rows") or []:
        lines.append(
            f"| {row.get('city')} `{row.get('icao')}` | {row.get('primary_axis')} | "
            f"{row.get('candidate_labels') or ''} | {row.get('quote_rows') or 0} | "
            f"{row.get('actual_bucket') or ''} | {row.get('reasons') or ''} | {row.get('action') or ''} |"
        )
    if not payload.get("degraded_rows"):
        lines.append("| - | - | - | - | - | No degraded cities | - |")
    lines.extend(
        [
            "",
            "## Shadow Candidates",
            "",
            "| City | Class | Side | Bucket | Price | Score | Axis | Blockers | Action |",
            "|---|---|---|---:|---:|---:|---|---|---|",
        ]
    )
    for row in payload.get("shadow_rows") or []:
        lines.append(
            f"| {row.get('city')} `{row.get('icao')}` | {row.get('thermal_core_label') or ''} | "
            f"{row.get('side') or ''} | {row.get('bucket_c') or ''} | {row.get('price') or ''} | "
            f"{row.get('score') or ''} | {row.get('primary_axis') or ''} | "
            f"{row.get('blockers') or ''} | {row.get('action') or ''} |"
        )
    if not payload.get("shadow_rows"):
        lines.append("| - | - | - | - | - | - | - | No shadow candidates | - |")
    lines.extend(
        [
            "",
            "## Rule",
            "",
            "- `source`, `token`, and `quote` are hard readiness gaps.",
            "- `price` means do not chase; improve earlier detection.",
            "- `strategy_promotion` means shadow class is useful but not live-safe yet.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_live_gap_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_live_gap_audit()
    summary = payload["summary"]
    print(
        "thermal_core_live_gap_audit "
        f"degraded={summary.get('degraded_cities')} "
        f"shadow={summary.get('shadow_candidates')} "
        f"live_pass={summary.get('live_pass')} "
        f"axes={summary.get('by_axis')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
