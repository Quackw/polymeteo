#!/usr/bin/env python3
"""Build the upper-bucket NO early micro-live corridor.

By default this prepares a manual-review corridor for $1 micro-live rehearsal.
When explicitly armed through the operator env confirmation, allowed rows are
reported as live-ready so downstream reports do not mix manual-only wording with
an enabled live corridor.
"""

from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.thermal_core_upper_no_micro_live_review_package import (  # noqa: E402
    BACKFILL_SUMMARY_JSON,
    DEFAULT_CITY_BLOCKLIST,
    EXECUTOR_JSON,
    EXIT_JSON,
    LIVE_GAP_JSON,
    MAX_CURRENT_MODEL_SPREAD_C,
    MAX_CURRENT_SOURCE_AGE_MIN,
    MAX_ENTRY_NO,
    GOLD_TIER_ENTRY_NO_CAP,
    GOLD_TIER_MAX_MODEL_SPREAD_C,
    GOLD_TIER_MAX_SOURCE_AGE_MIN,
    GOLD_TIER_MAX_TRADES_PER_DAY,
    MICRO_LIVE_ALLOWED_LABELS,
    MICRO_LIVE_MAX_TRADES_PER_DAY_RANGE,
    MIN_ENTRY_NO,
    MIN_REVIEW_CITY_COUNT,
    MIN_REVIEW_CLOSED,
    MIN_REVIEW_WIN_RATE,
    PROMOTION_JSON,
    PROPOSED_DAILY_LOSS_STOP_USD,
    PROPOSED_MAX_OPEN_TRADES,
    PROPOSED_MAX_TRADES_PER_CITY_DAY,
    PROPOSED_MAX_TRADES_PER_DAY,
    PROPOSED_STAKE_USD,
    PAPER_ONLY_ENTRY_NO_CAP,
    RESEARCH_ONLY_ENTRY_NO_CAP,
    STOP_EXIT_NO,
    STRATEGY,
    TARGET_EXIT_NO,
    TIMEOUT_MINUTES,
    current_review_rows,
    current_row_gate_blockers,
    degraded_icaos,
    payload_rows,
    promotion_row,
    read_json,
    safe_float,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_ENRICHER_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
LIVE_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.csv"
ARM_CONFIRM_PHRASE = "I_ACCEPT_UPPER_NO_REAL_MONEY_RISK"
ARM_ENV = "POLYMETEO_UPPER_NO_MICRO_LIVE_ARM_CONFIRM"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def city_blocklist_from(live_gap_payload: Mapping[str, Any]) -> set[str]:
    blocklist = set(DEFAULT_CITY_BLOCKLIST)
    for row in payload_rows(live_gap_payload):
        if str(row.get("city_blocklisted") or "").lower() in {"1", "true", "yes"}:
            blocklist.add(str(row.get("icao") or "").upper())
    return {icao for icao in blocklist if icao}


def historical_backfill_reference(backfill_payload: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "rows": int(backfill_payload.get("rows") or 0),
        "real_orders_sent": int(backfill_payload.get("real_orders_sent") or 0),
        "by_icao": dict(backfill_payload.get("by_icao") or {}),
        "by_local_date": dict(backfill_payload.get("by_local_date") or {}),
        "policy": backfill_payload.get("policy"),
    }


def shadow_reference(exit_payload: Mapping[str, Any], backfill_payload: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    summary = exit_payload.get("summary") if isinstance(exit_payload.get("summary"), Mapping) else {}
    rows = [row for row in payload_rows(exit_payload) if str(row.get("strategy") or "") == STRATEGY]
    closed = int(summary.get("closed") or 0)
    wins = int(summary.get("wins") or 0)
    losses = int(summary.get("losses_or_flat") or 0)
    pending = int(summary.get("pending") or 0)
    total = int(summary.get("early_orders") or len(rows))
    backfill_rows = int((backfill_payload or {}).get("rows") or 0)
    return {
        "total": total,
        "native_or_server_shadow_orders": total,
        "historical_backfill_orders": backfill_rows,
        "closed": closed,
        "wins": wins,
        "losses_or_flat": losses,
        "pending": pending,
        "win_rate_closed": safe_float(summary.get("win_rate_closed")),
        "paper_pnl_usd": safe_float(summary.get("paper_pnl_usd")),
        "city_count": int(summary.get("city_count") or len({str(row.get("icao") or "").upper() for row in rows if row.get("icao")})),
    }


def evidence_blockers(reference: Mapping[str, Any], promotion_verdict: str, promotion_reason: str = "") -> list[str]:
    blockers: list[str] = []
    closed = int(reference.get("closed") or 0)
    city_count = int(reference.get("city_count") or 0)
    win_rate = safe_float(reference.get("win_rate_closed"))
    pnl = safe_float(reference.get("paper_pnl_usd"))
    promotion_waits_only_for_strict_cap = (
        promotion_verdict == "collect_more" and "strict cap 0.08 clean closed sample too small" in promotion_reason
    )
    if promotion_verdict != "eligible_for_operator_live_review" and not promotion_waits_only_for_strict_cap:
        blockers.append(f"promotion_not_eligible:{promotion_verdict or 'missing'}")
    if closed < MIN_REVIEW_CLOSED:
        blockers.append(f"closed_sample_too_small:{closed}<{MIN_REVIEW_CLOSED}")
    if city_count < MIN_REVIEW_CITY_COUNT:
        blockers.append(f"city_count_too_small:{city_count}<{MIN_REVIEW_CITY_COUNT}")
    if win_rate < MIN_REVIEW_WIN_RATE:
        blockers.append(f"win_rate_too_low:{win_rate:.3f}<{MIN_REVIEW_WIN_RATE:.3f}")
    if pnl <= 0:
        blockers.append(f"paper_pnl_not_positive:{pnl:.4f}")
    return blockers


def row_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    bucket = safe_float(row.get("bucket_c"), -9999.0)
    bucket_key = "" if bucket == -9999.0 else f"{bucket:g}"
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("thermal_core_label") or row.get("label") or ""),
        str(row.get("side") or "").upper(),
        bucket_key,
    )


def live_corridor_lookup(live_corridor_payload: Mapping[str, Any]) -> dict[tuple[str, str, str, str, str], Mapping[str, Any]]:
    lookup: dict[tuple[str, str, str, str, str], Mapping[str, Any]] = {}
    for row in payload_rows(live_corridor_payload):
        key = row_key(row)
        if all(key):
            lookup[key] = row
    return lookup


def first_present(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", "—"):
            return value
    return None


def entry_tier_for_price(price: Any) -> str:
    value = safe_float(price, -1.0)
    if MIN_ENTRY_NO <= value <= MAX_ENTRY_NO:
        return "base_live"
    if MAX_ENTRY_NO < value <= GOLD_TIER_ENTRY_NO_CAP:
        return "gold_tier"
    return "blocked"


def current_review_rows_from_quote_enricher(
    quote_payload: Mapping[str, Any], live_corridor_payload: Mapping[str, Any] | None = None
) -> list[Dict[str, Any]]:
    corridor_by_key = live_corridor_lookup(live_corridor_payload or {})
    rows: list[Dict[str, Any]] = []
    for row in payload_rows(quote_payload):
        label = str(row.get("thermal_core_label") or "")
        if label not in MICRO_LIVE_ALLOWED_LABELS:
            continue
        if str(row.get("side") or "").upper() != "NO":
            continue
        corridor_row = corridor_by_key.get(row_key(row), {})
        rows.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city") or row.get("icao"),
                "local_date": row.get("local_date"),
                "label": label,
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "candidate_no_price": row.get("fresh_price") or row.get("fresh_no_price") or row.get("candidate_side_price"),
                "actual_market_bucket": first_present(row.get("actual_market_bucket"), corridor_row.get("actual_market_bucket")),
                "source_audit_status": first_present(row.get("source_audit_status"), corridor_row.get("source_audit_status")),
                "source_audit_grade": first_present(row.get("source_audit_grade"), corridor_row.get("source_audit_grade")),
                "source_audit_issues": first_present(row.get("source_audit_issues"), corridor_row.get("source_audit_issues")),
                "fresh_age_min": first_present(
                    row.get("thermal_core_actual_temp_age_min"), corridor_row.get("thermal_core_actual_temp_age_min")
                ),
                "model_spread_c": first_present(row.get("model_spread_c"), corridor_row.get("model_spread_c")),
                "topology_status": row.get("quote_status"),
                "token_bridge_status": row.get("token_bridge_status"),
                "no_token_id": row.get("no_token_id"),
                "expected_remaining_gain_c": row.get("thermal_core_expected_remaining_gain_c"),
                "quote_review_eligible": row.get("thermal_core_review_eligible"),
                "quote_review_reason": row.get("thermal_core_review_reason"),
                "review_decision": "manual_review_only_not_live",
            }
        )
    rows.sort(key=lambda row: (safe_float(row.get("candidate_no_price"), 1.0), str(row.get("icao"))))
    return rows


def build_payload(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    promotion_json: Path = PROMOTION_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    backfill_summary_json: Path = BACKFILL_SUMMARY_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_json, {})
    executor_payload = read_json(executor_json, {})
    promotion_payload = read_json(promotion_json, {})
    live_gap_payload = read_json(live_gap_json, {})
    backfill_payload = read_json(backfill_summary_json, {})
    quote_payload = read_json(quote_enricher_json, {})
    live_corridor_payload = read_json(live_corridor_json, {})

    reference = shadow_reference(
        exit_payload if isinstance(exit_payload, Mapping) else {},
        backfill_payload if isinstance(backfill_payload, Mapping) else {},
    )
    promotion = promotion_row(promotion_payload if isinstance(promotion_payload, Mapping) else {})
    promotion_verdict = str(promotion.get("promotion_verdict") or "")
    degraded = degraded_icaos(live_gap_payload if isinstance(live_gap_payload, Mapping) else {})
    city_blocklist = city_blocklist_from(live_gap_payload if isinstance(live_gap_payload, Mapping) else {})

    use_quote_current_rows = executor_json == EXECUTOR_JSON
    rows = (
        current_review_rows_from_quote_enricher(
            quote_payload if isinstance(quote_payload, Mapping) else {},
            live_corridor_payload if isinstance(live_corridor_payload, Mapping) else {},
        )
        if use_quote_current_rows
        else []
    )
    if not rows:
        rows = current_review_rows(executor_payload if isinstance(executor_payload, Mapping) else {})
    allowed_rows: list[Dict[str, Any]] = []
    blocked_rows: list[Dict[str, Any]] = []
    for row in rows:
        blockers = current_row_gate_blockers(row, degraded=degraded, city_blocklist=city_blocklist)
        item = dict(row)
        item["corridor_gate"] = "ready_manual_only" if not blockers else "blocked"
        item["corridor_blockers"] = blockers
        item["real_money_enabled"] = False
        item["requires_explicit_confirmation"] = True
        item["stake_usd"] = PROPOSED_STAKE_USD
        item["max_trades_per_day"] = PROPOSED_MAX_TRADES_PER_DAY
        item["entry_tier"] = entry_tier_for_price(item.get("candidate_no_price"))
        if item["entry_tier"] == "gold_tier":
            item["max_trades_per_day"] = GOLD_TIER_MAX_TRADES_PER_DAY
        if blockers:
            blocked_rows.append(item)
        else:
            allowed_rows.append(item)
    executor_blocked_rows: list[Dict[str, Any]] = []
    for source_row in payload_rows(executor_payload if isinstance(executor_payload, Mapping) else {}):
        if str(source_row.get("early_executor_decision") or "") == "actionable_shadow":
            continue
        if str(source_row.get("thermal_core_label") or "") not in MICRO_LIVE_ALLOWED_LABELS:
            continue
        executor_blocked_rows.append(
            {
                "corridor_gate": "blocked_before_corridor",
                "icao": str(source_row.get("icao") or "").upper(),
                "city": source_row.get("city") or source_row.get("icao"),
                "local_date": source_row.get("local_date"),
                "label": source_row.get("thermal_core_label"),
                "side": source_row.get("side"),
                "bucket_c": source_row.get("bucket_c"),
                "candidate_no_price": source_row.get("candidate_side_price") or source_row.get("candidate_no_price") or source_row.get("price"),
                "actual_market_bucket": source_row.get("actual_market_bucket"),
                "corridor_blockers": list(source_row.get("early_executor_blockers") or []),
                "real_money_enabled": False,
                "requires_explicit_confirmation": True,
                "stake_usd": PROPOSED_STAKE_USD,
                "max_trades_per_day": PROPOSED_MAX_TRADES_PER_DAY,
            }
        )

    blockers = evidence_blockers(reference, promotion_verdict, str(promotion.get("promotion_reason") or ""))
    if rows and not allowed_rows:
        blockers.append("no_allowed_current_rows")
    if bool(isinstance(exit_payload, Mapping) and exit_payload.get("real_polymarket_order_sent")):
        blockers.append("exit_monitor_reports_real_order_sent")
    if bool(isinstance(exit_payload, Mapping) and exit_payload.get("live_flags_changed")):
        blockers.append("exit_monitor_reports_live_flags_changed")

    base_status = "ready_manual_only" if not blockers else "blocked"
    armed = base_status == "ready_manual_only" and os.getenv(ARM_ENV) == ARM_CONFIRM_PHRASE
    status = "ready_live" if armed else base_status
    for row in allowed_rows:
        row["corridor_gate"] = status
        row["real_money_enabled"] = armed
        row["review_decision"] = "operator_live_enabled" if armed else "manual_review_only_not_live"
    gate_counts = Counter(str(row.get("corridor_gate") or "unknown") for row in allowed_rows + blocked_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_micro_live_corridor",
        "read_only": not armed,
        "strategy": STRATEGY,
        "status": status,
        "micro_live_enabled": armed,
        "real_money_enabled": armed,
        "real_money_requires_explicit_confirmation": True,
        "auto_promotion_allowed": False,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "upper_no_early_exit_monitor": str(exit_json),
            "upper_no_early_executor": str(executor_json),
            "strategy_promotion_audit": str(promotion_json),
            "live_gap_audit": str(live_gap_json),
            "upper_no_early_historical_backfill_summary": str(backfill_summary_json),
            "thermal_core_quote_enricher": str(quote_enricher_json),
            "thermal_core_live_corridor": str(live_corridor_json),
        },
        "summary": {
            "status": status,
            "allowed_rows": len(allowed_rows),
            "blocked_rows": len(blocked_rows),
            "blocked_before_corridor_rows": len(executor_blocked_rows),
            "hard_blockers": len(blockers),
            "by_gate": dict(gate_counts),
            "shadow_reference": reference,
            "historical_backfill": historical_backfill_reference(
                backfill_payload if isinstance(backfill_payload, Mapping) else {}
            ),
            "promotion_verdict": promotion_verdict,
            "promotion_reason": promotion.get("promotion_reason"),
            "arm_env": ARM_ENV,
            "armed": armed,
        },
        "hard_blockers": blockers,
        "policy": {
            "operator_approval_required": True,
            "real_money_requires_explicit_confirmation": True,
            "arm_confirm_required": ARM_CONFIRM_PHRASE,
            "allowed_strategy": STRATEGY,
            "allowed_side": "NO",
            "allowed_labels": sorted(MICRO_LIVE_ALLOWED_LABELS),
            "entry_no_price_min": MIN_ENTRY_NO,
            "entry_no_price_max": MAX_ENTRY_NO,
            "gold_tier_entry_no_price_max": GOLD_TIER_ENTRY_NO_CAP,
            "gold_tier_max_source_age_min": GOLD_TIER_MAX_SOURCE_AGE_MIN,
            "gold_tier_max_model_spread_c": GOLD_TIER_MAX_MODEL_SPREAD_C,
            "gold_tier_max_trades_per_day": GOLD_TIER_MAX_TRADES_PER_DAY,
            "paper_only_entry_no_cap": PAPER_ONLY_ENTRY_NO_CAP,
            "research_only_entry_no_cap": RESEARCH_ONLY_ENTRY_NO_CAP,
            "stake_usd": PROPOSED_STAKE_USD,
            "max_trades_per_day_range": MICRO_LIVE_MAX_TRADES_PER_DAY_RANGE,
            "max_trades_per_day": PROPOSED_MAX_TRADES_PER_DAY,
            "max_open_trades": PROPOSED_MAX_OPEN_TRADES,
            "max_trades_per_city_day": PROPOSED_MAX_TRADES_PER_CITY_DAY,
            "daily_loss_stop_usd": PROPOSED_DAILY_LOSS_STOP_USD,
            "target_exit_no_price": TARGET_EXIT_NO,
            "stop_exit_no_price": STOP_EXIT_NO,
            "timeout_minutes": TIMEOUT_MINUTES,
            "max_source_age_min": MAX_CURRENT_SOURCE_AGE_MIN,
            "max_model_spread_c": MAX_CURRENT_MODEL_SPREAD_C,
            "city_blocklist": sorted(city_blocklist),
        },
        "allowed_rows": allowed_rows,
        "blocked_rows": blocked_rows,
        "blocked_before_corridor_rows": executor_blocked_rows,
        "rows": allowed_rows + blocked_rows + executor_blocked_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    policy = payload.get("policy") if isinstance(payload.get("policy"), Mapping) else {}
    reference = summary.get("shadow_reference") if isinstance(summary.get("shadow_reference"), Mapping) else {}
    backfill = summary.get("historical_backfill") if isinstance(summary.get("historical_backfill"), Mapping) else {}
    lines = [
        "# Upper-Bucket NO Micro-Live Corridor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only corridor. No real orders, no live flags, no micro-live entries.",
        "",
        "## Status",
        "",
        f"- Status: **{payload.get('status')}**",
        f"- Micro-live enabled: **{payload.get('micro_live_enabled')}**",
        f"- Real-money enabled: **{payload.get('real_money_enabled')}**",
        f"- Explicit confirmation required: **{payload.get('real_money_requires_explicit_confirmation')}**",
        f"- Hard blockers: `{payload.get('hard_blockers')}`",
        "",
        "## Shadow Reference",
        "",
        f"- Total / closed / pending: **{reference.get('total')} / {reference.get('closed')} / {reference.get('pending')}**",
        f"- Historical backfill rows: **{backfill.get('rows')}** (separate, not native executor history)",
        f"- Wins / losses-or-flat: **{reference.get('wins')} / {reference.get('losses_or_flat')}**",
        f"- Win rate / PnL / cities: **{reference.get('win_rate_closed')} / {reference.get('paper_pnl_usd')} / {reference.get('city_count')}**",
        "",
        "## Limits",
        "",
        f"- Stake: **${policy.get('stake_usd')}**",
        f"- Max trades/day: **{policy.get('max_trades_per_day')}** (range {policy.get('max_trades_per_day_range')})",
        f"- Max open / city-day: **{policy.get('max_open_trades')} / {policy.get('max_trades_per_city_day')}**",
        f"- Source age / model spread caps: **{policy.get('max_source_age_min')}m / {policy.get('max_model_spread_c')}C**",
        "",
        "## Rows",
        "",
        "| Gate | City | ICAO | Label | Bucket | NO price | Blockers |",
        "|---|---|---|---|---:|---:|---|",
    ]
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        lines.append("| - | - | - | - | - | - | No current actionable rows |")
    for row in rows:
        lines.append(
            f"| {row.get('corridor_gate')} | {row.get('city')} | `{row.get('icao')}` | {row.get('label')} | "
            f"{row.get('bucket_c')} | {row.get('candidate_no_price')} | {row.get('corridor_blockers')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    write_csv(
        output_csv,
        rows,
        [
            "corridor_gate",
            "icao",
            "city",
            "local_date",
            "label",
            "side",
            "bucket_c",
            "candidate_no_price",
            "actual_market_bucket",
            "source_audit_status",
            "source_audit_grade",
            "source_audit_issues",
            "fresh_age_min",
            "model_spread_c",
            "topology_status",
            "token_bridge_status",
            "no_token_id",
            "corridor_blockers",
            "stake_usd",
            "max_trades_per_day",
            "real_money_enabled",
            "requires_explicit_confirmation",
        ],
    )


def run_thermal_core_upper_no_micro_live_corridor(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    promotion_json: Path = PROMOTION_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    backfill_summary_json: Path = BACKFILL_SUMMARY_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=backfill_summary_json,
        quote_enricher_json=quote_enricher_json,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_micro_live_corridor()
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    print(
        "thermal_core_upper_no_micro_live_corridor "
        f"status={payload.get('status')} "
        f"allowed={summary.get('allowed_rows')} "
        f"blocked={summary.get('blocked_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
