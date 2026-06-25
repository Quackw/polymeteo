#!/usr/bin/env python3
"""Audit whether thermal-core opportunities are early, late, or mechanically blocked.

Read-only: no orders, no live flag edits.  The goal is to separate a real
absence of edge from a missed entry, stale source, missing token, or review
path mismatch before we touch live execution.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_closeout_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_early_entry_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_early_entry_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_early_entry_audit.csv"

MIN_PRICE = 0.01
POST_PEAK_NO_LIVE_CAP = 0.22
CONFIRMED_LAG_SHADOW_YES_CAP = 0.40
FAST_WARM_TOUCH_YES_CAP = 0.12
PRE_PEAK_STALL_SHADOW_NO_CAP = 0.35
MAX_CORRIDOR_SNAPSHOT_AGE_H = 24.0
MAX_ROW_LOCAL_DATE_LAG_DAYS = 1

STATION_ALIASES = {
    "LFPG": "LFPB",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_utc(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def source_age_hours(source_generated_at: Any, audit_generated_at: Any) -> Optional[float]:
    source_dt = parse_utc(source_generated_at)
    audit_dt = parse_utc(audit_generated_at)
    if source_dt is None or audit_dt is None:
        return None
    return max(0.0, (audit_dt - source_dt).total_seconds() / 3600.0)


def row_local_date_lag_days(row: Mapping[str, Any], audit_generated_at: Any) -> Optional[int]:
    audit_dt = parse_utc(audit_generated_at)
    if audit_dt is None:
        return None
    value = str(row.get("local_date") or row.get("target_local_date") or "").strip()
    if not value:
        return None
    try:
        row_date = datetime.fromisoformat(value).date()
    except ValueError:
        return None
    return (audit_dt.date() - row_date).days


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return STATION_ALIASES.get(code, code)


def normalize_bucket(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if math.isclose(parsed, round(parsed), abs_tol=1e-9):
        return float(int(round(parsed)))
    return round(parsed, 3)


def row_key(row: Mapping[str, Any]) -> tuple[str, str, Optional[float], str, str]:
    return (
        normalize_icao(row.get("icao")),
        str(row.get("local_date") or row.get("target_local_date") or "").strip(),
        normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label")),
        str(row.get("side") or "").strip().upper(),
        str(row.get("thermal_core_label") or row.get("label") or "").strip(),
    )


def side_price(row: Mapping[str, Any]) -> Optional[float]:
    side = str(row.get("side") or "").upper()
    if side == "NO":
        return safe_float(
            row.get("thermal_core_corridor_price"),
            safe_float(row.get("fresh_no_price"), safe_float(row.get("no_price"), safe_float(row.get("price")))),
        )
    if side == "YES":
        return safe_float(
            row.get("thermal_core_corridor_price"),
            safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_probability"), safe_float(row.get("price")))),
        )
    return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("price")))


def price_cap_for(row: Mapping[str, Any]) -> Optional[float]:
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").upper()
    if label == "post_peak_upper_NO" and side == "NO":
        return POST_PEAK_NO_LIVE_CAP
    if label == "confirmed_bucket_lag" and side == "YES":
        return CONFIRMED_LAG_SHADOW_YES_CAP
    if label == "fast_warm_breakout" and side == "YES":
        return FAST_WARM_TOUCH_YES_CAP
    if label == "pre_peak_stall_upper_NO" and side == "NO":
        return PRE_PEAK_STALL_SHADOW_NO_CAP
    return None


def infer_timing(row: Mapping[str, Any], price: Optional[float]) -> str:
    timing = str(row.get("opportunity_timing") or "").strip()
    if timing:
        return timing
    cap = price_cap_for(row)
    if price is None:
        return "quote_missing"
    if price < MIN_PRICE:
        return "missed_repricing_too_late"
    if cap is not None and price > cap:
        return "too_expensive_now"
    return "tradable_now"


def closeout_index(payload: Mapping[str, Any]) -> dict[tuple[str, str, Optional[float], str, str], Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: dict[tuple[str, str, Optional[float], str, str], Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        key = row_key(row)
        output[key] = row
    return output


def critical_blockers(row: Mapping[str, Any]) -> list[str]:
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    critical_prefixes = (
        "missing_side_token_id",
        "missing_side_price",
        "thermal_source_conflict",
        "actual_temp_stale_for_live",
        "city_passport_degraded_actual_bucket_required",
        "quote_not_ok",
    )
    return [item for item in blockers if item.startswith(critical_prefixes)]


def recommendation_for(row: Mapping[str, Any], price: Optional[float], timing: str) -> tuple[str, str]:
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").upper()
    decision = str(row.get("thermal_core_corridor_decision") or "")
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    critical = critical_blockers(row)

    if decision == "pass_live_corridor":
        return "candidate_for_live_review", "passed thermal-core live corridor"
    if timing == "missed_repricing_too_late":
        return "missed_opportunity_learn_only", f"{label or 'thermal'} repriced below tradable floor before execution"
    if label == "post_peak_upper_NO" and side == "NO":
        if timing == "too_expensive_now":
            return "wait_or_shadow", "NO is still too expensive for the live cap"
        if timing == "tradable_now":
            if critical:
                return "fix_mechanics_before_live", "; ".join(critical)
            if any(item.startswith("review_verdict_not_operator_review") for item in blockers):
                return "fix_review_path_before_live", "thermal edge exists but review verdict blocks live path"
            return "operator_review_needed", "thermal edge is tradable but not promoted to live"
    if label == "pre_peak_stall_upper_NO" and side == "NO":
        if timing == "too_expensive_now":
            return "wait_for_cheaper_pre_peak_no", "early upper-NO exists, but NO is not cheap enough for shadow review"
        if timing == "tradable_now":
            if critical:
                return "fix_mechanics_before_live", "; ".join(critical)
            return "pre_peak_stall_shadow_review", "early upper-NO candidate; collect shadow closeout before live promotion"
        return "collect_pre_peak_stall", "pre-peak stall needs fresher quote/timing before review"
    if label == "fast_warm_breakout":
        return "touch_exit_shadow_only", "fast warm loses as hold-to-settlement; needs touch-exit executor"
    if label == "confirmed_bucket_lag":
        if timing == "tradable_now":
            return "shadow_priority_not_live", "confirmed lag is still weak as hold-to-settlement YES"
        return "collect_or_reject", "confirmed lag price/timing is not ready"
    if label == "wrong_bucket_NO_watch":
        return "shadow_watchlist", "watch class needs more closeout samples"
    if price is None:
        return "quote_path_missing", "no fresh side price"
    return "collect_more", "no live-ready rule matched"


def audit_rows(
    corridor_rows: Sequence[Mapping[str, Any]],
    *,
    closeouts: Mapping[tuple[str, str, Optional[float], str, str], Mapping[str, Any]],
    source_stale: bool = False,
    generated_at_utc: Optional[str] = None,
) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in corridor_rows:
        if not isinstance(row, Mapping):
            continue
        price = side_price(row)
        timing = infer_timing(row, price)
        rec, reason = recommendation_for(row, price, timing)
        if source_stale:
            timing = "historical_source_snapshot"
            rec = "historical_learn_only"
            reason = "thermal-core corridor snapshot is stale; keep row for history, not active early-entry repair"
        else:
            local_date_lag_days = row_local_date_lag_days(row, generated_at_utc)
            if local_date_lag_days is not None and local_date_lag_days > MAX_ROW_LOCAL_DATE_LAG_DAYS:
                timing = "historical_local_date"
                rec = "historical_learn_only"
                reason = "thermal-core row local_date is historical; keep row for history, not active early-entry repair"
        key = row_key(row)
        closeout = closeouts.get(key) or {}
        output.append(
            {
                "icao": normalize_icao(row.get("icao")),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "thermal_core_label": row.get("thermal_core_label"),
                "side": str(row.get("side") or "").upper(),
                "bucket_c": normalize_bucket(row.get("bucket_c")),
                "price": price,
                "price_cap": price_cap_for(row),
                "opportunity_timing": timing,
                "corridor_decision": row.get("thermal_core_corridor_decision"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "score": row.get("thermal_core_corridor_score") or row.get("thermal_core_live_review_score"),
                "blockers": [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])],
                "critical_blockers": critical_blockers(row),
                "recommendation": rec,
                "recommendation_reason": reason,
                "closeout_status": closeout.get("status"),
                "closeout_outcome": closeout.get("outcome"),
                "actual_max_c": closeout.get("actual_max_c"),
                "actual_market_bucket": closeout.get("actual_market_bucket"),
            }
        )
    rank = {
        "candidate_for_live_review": 0,
        "operator_review_needed": 1,
        "fix_review_path_before_live": 2,
        "fix_mechanics_before_live": 3,
        "pre_peak_stall_shadow_review": 4,
        "missed_opportunity_learn_only": 5,
        "wait_for_cheaper_pre_peak_no": 6,
        "shadow_priority_not_live": 7,
        "touch_exit_shadow_only": 8,
    }
    output.sort(
        key=lambda item: (
            rank.get(str(item.get("recommendation")), 20),
            str(item.get("opportunity_timing") or ""),
            -float(item.get("score") or 0.0),
            float(item.get("price") if item.get("price") is not None else 99.0),
        )
    )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    recommendations = Counter(str(row.get("recommendation") or "unknown") for row in rows)
    timings = Counter(str(row.get("opportunity_timing") or "unknown") for row in rows)
    labels = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    blockers: Counter[str] = Counter()
    for row in rows:
        blockers.update(str(item) for item in (row.get("blockers") or []))
    return {
        "rows": len(rows),
        "candidate_for_live_review": recommendations.get("candidate_for_live_review", 0),
        "operator_review_needed": recommendations.get("operator_review_needed", 0),
        "fix_review_path_before_live": recommendations.get("fix_review_path_before_live", 0),
        "fix_mechanics_before_live": recommendations.get("fix_mechanics_before_live", 0),
        "pre_peak_stall_shadow_review": recommendations.get("pre_peak_stall_shadow_review", 0),
        "wait_for_cheaper_pre_peak_no": recommendations.get("wait_for_cheaper_pre_peak_no", 0),
        "missed_opportunity_learn_only": recommendations.get("missed_opportunity_learn_only", 0),
        "historical_learn_only": recommendations.get("historical_learn_only", 0),
        "tradable_now": timings.get("tradable_now", 0),
        "missed_repricing_too_late": timings.get("missed_repricing_too_late", 0),
        "historical_source_snapshot": timings.get("historical_source_snapshot", 0),
        "historical_local_date": timings.get("historical_local_date", 0),
        "too_expensive_now": timings.get("too_expensive_now", 0),
        "by_recommendation": dict(recommendations),
        "by_opportunity_timing": dict(timings),
        "by_label": dict(labels),
        "top_blockers": dict(blockers.most_common(12)),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    source_status = payload.get("source_status") if isinstance(payload.get("source_status"), Mapping) else {}
    lines = [
        "# Thermal Core Early Entry Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Corridor source: `{source_status.get('thermal_core_live_corridor_generated_at')}` "
        f"(age_h={source_status.get('thermal_core_live_corridor_age_h')}, "
        f"stale={source_status.get('thermal_core_live_corridor_stale')})",
        "",
        "Mode: **read-only operator audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Live review candidates: **{summary.get('candidate_for_live_review')}**",
        f"- Tradable but needs operator/review path: **{summary.get('operator_review_needed')}**",
        f"- Review path fixes: **{summary.get('fix_review_path_before_live')}**",
        f"- Mechanics fixes: **{summary.get('fix_mechanics_before_live')}**",
        f"- Pre-peak stall shadow reviews: **{summary.get('pre_peak_stall_shadow_review')}**",
        f"- Missed because repriced too late: **{summary.get('missed_opportunity_learn_only')}**",
        f"- Historical/source-stale learn-only rows: **{summary.get('historical_learn_only')}**",
        f"- Timing: `{summary.get('by_opportunity_timing')}`",
        "",
        "## Rows",
        "",
        "| Recommendation | Timing | Class | Side | City | Bucket | Price | Cap | Score | Reason |",
        "|---|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            "| {rec} | {timing} | {label} | {side} | {city}/{icao} | {bucket} | {price} | {cap} | {score} | {reason} |".format(
                rec=row.get("recommendation"),
                timing=row.get("opportunity_timing"),
                label=row.get("thermal_core_label"),
                side=row.get("side"),
                city=row.get("city"),
                icao=row.get("icao"),
                bucket=row.get("bucket_c"),
                price=row.get("price"),
                cap=row.get("price_cap"),
                score=row.get("score"),
                reason=row.get("recommendation_reason"),
            )
        )
    if not payload.get("rows"):
        lines.append("| collect_more | none | none | - | - | - | - | - | - | No active thermal-core candidates in current snapshot |")
    lines.extend(
        [
            "",
            "## Operator Rule",
            "",
            "- If `candidate_for_live_review` appears, it is the only class that should approach micro-live now.",
            "- If rows are `missed_opportunity_learn_only`, we need earlier detection/quote refresh, not looser live gates.",
            "- If rows are `fix_review_path_before_live` or `fix_mechanics_before_live`, the edge may exist but execution plumbing is not clean enough.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "recommendation",
        "recommendation_reason",
        "opportunity_timing",
        "thermal_core_label",
        "side",
        "city",
        "icao",
        "local_date",
        "bucket_c",
        "price",
        "price_cap",
        "score",
        "corridor_decision",
        "corridor_permission",
        "closeout_status",
        "closeout_outcome",
        "actual_max_c",
        "actual_market_bucket",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})


def build_payload(
    *,
    corridor_json: Path = CORRIDOR_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    corridor = read_json(corridor_json, {})
    closeout = read_json(closeout_json, {})
    corridor_rows = corridor.get("rows") if isinstance(corridor.get("rows"), list) else []
    closeouts = closeout_index(closeout)
    corridor_generated_at = corridor.get("generated_at_utc") or corridor.get("generated_at")
    corridor_age_h = source_age_hours(corridor_generated_at, generated_at)
    source_stale = corridor_age_h is not None and corridor_age_h > MAX_CORRIDOR_SNAPSHOT_AGE_H
    rows = audit_rows(
        corridor_rows,
        closeouts=closeouts,
        source_stale=source_stale,
        generated_at_utc=generated_at if corridor_generated_at else None,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "thermal_core_early_entry_audit_read_only",
        "policy": {
            "min_price": MIN_PRICE,
            "post_peak_no_live_cap": POST_PEAK_NO_LIVE_CAP,
            "confirmed_lag_shadow_yes_cap": CONFIRMED_LAG_SHADOW_YES_CAP,
            "fast_warm_touch_yes_cap": FAST_WARM_TOUCH_YES_CAP,
            "pre_peak_stall_shadow_no_cap": PRE_PEAK_STALL_SHADOW_NO_CAP,
            "max_corridor_snapshot_age_h": MAX_CORRIDOR_SNAPSHOT_AGE_H,
            "max_row_local_date_lag_days": MAX_ROW_LOCAL_DATE_LAG_DAYS,
        },
        "source_status": {
            "thermal_core_live_corridor_generated_at": corridor_generated_at,
            "thermal_core_live_corridor_age_h": round(corridor_age_h, 3) if corridor_age_h is not None else None,
            "thermal_core_live_corridor_stale": source_stale,
        },
        "source_paths": {
            "thermal_core_live_corridor": str(corridor_json),
            "thermal_core_closeout_monitor": str(closeout_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_thermal_core_early_entry_audit(
    *,
    corridor_json: Path = CORRIDOR_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_early_entry_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_early_entry_audit "
        f"rows={summary.get('rows')} "
        f"live_candidates={summary.get('candidate_for_live_review')} "
        f"missed={summary.get('missed_opportunity_learn_only')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
