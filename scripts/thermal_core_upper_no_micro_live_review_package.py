#!/usr/bin/env python3
"""Build a manual micro-live review package for upper-bucket NO early.

Read-only. This does not place orders, does not write micro-live entries, and
does not change live flags. It packages the evidence, proposed limits, and hard
guards for an operator decision.
"""

from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_upper_no_shadow_integrity_audit import build_payload as build_integrity_payload  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXIT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
EXECUTOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.json"
PROMOTION_JSON = ANALYSIS_DIR / "thermal_core_strategy_promotion_audit.json"
LIVE_GAP_JSON = ANALYSIS_DIR / "thermal_core_live_gap_audit.json"
ROUTER_JSON = ANALYSIS_DIR / "thermal_core_strategy_router.json"
BACKFILL_SUMMARY_JSON = data_file("thermal_core_upper_no_early_orders_backfill_summary.json")
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_review_package.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_review_package.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_review_package.csv"

STRATEGY = "upper_bucket_NO_lag_early"


def env_float(name: str, default: float) -> float:
    try:
        return float(str(os.getenv(name, "")).replace(",", "."))
    except ValueError:
        return default


def env_int(name: str, default: int) -> int:
    try:
        return int(str(os.getenv(name, "")))
    except ValueError:
        return default


MIN_REVIEW_CLOSED = 8
MIN_REVIEW_CITY_COUNT = 3
MIN_REVIEW_WIN_RATE = 0.65
MIN_ECOLOGICAL_CAP_REVIEW_CLOSED = 8
MIN_ECOLOGICAL_CAP_REVIEW_WIN_RATE = 0.80
MIN_ENTRY_NO = 0.01
MAX_ENTRY_NO = env_float("POLYMETEO_UPPER_NO_MICRO_LIVE_MAX_ENTRY_NO", 0.18)
GOLD_TIER_ENTRY_NO_CAP = max(env_float("POLYMETEO_UPPER_NO_GOLD_TIER_ENTRY_NO_CAP", 0.25), MAX_ENTRY_NO)
PAPER_ONLY_ENTRY_NO_CAP = max(env_float("POLYMETEO_UPPER_NO_PAPER_ONLY_ENTRY_NO_CAP", MAX_ENTRY_NO), MAX_ENTRY_NO)
RESEARCH_ONLY_ENTRY_NO_CAP = max(
    env_float("POLYMETEO_UPPER_NO_RESEARCH_ONLY_ENTRY_NO_CAP", GOLD_TIER_ENTRY_NO_CAP),
    PAPER_ONLY_ENTRY_NO_CAP,
    GOLD_TIER_ENTRY_NO_CAP,
)
TARGET_EXIT_NO = 0.70
STOP_EXIT_NO = 0.08
TIMEOUT_MINUTES = 120
PROPOSED_STAKE_USD = 1.0
PROPOSED_MAX_TRADES_PER_DAY = env_int("POLYMETEO_UPPER_NO_MICRO_LIVE_MAX_TRADES_PER_DAY", 2)
PROPOSED_MAX_OPEN_TRADES = 1
PROPOSED_MAX_TRADES_PER_CITY_DAY = 1
PROPOSED_DAILY_LOSS_STOP_USD = 1.0
MAX_CURRENT_SOURCE_AGE_MIN = 30.0
MAX_CURRENT_MODEL_SPREAD_C = 2.5
GOLD_TIER_MAX_SOURCE_AGE_MIN = 15.0
GOLD_TIER_MAX_MODEL_SPREAD_C = 1.0
GOLD_TIER_MAX_TRADES_PER_DAY = 1
MICRO_LIVE_MAX_TRADES_PER_DAY_RANGE = [1, PROPOSED_MAX_TRADES_PER_DAY]
DEFAULT_CITY_BLOCKLIST = {
    "UUWW",
}
MICRO_LIVE_ALLOWED_LABELS = {
    "post_peak_upper_NO",
}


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


def payload_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def promotion_row(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    for row in payload_rows(payload):
        if str(row.get("class") or "") == STRATEGY:
            return row
    return {}


def backfill_summary(payload: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "rows": int(payload.get("rows") or 0),
        "real_orders_sent": int(payload.get("real_orders_sent") or 0),
        "by_icao": dict(payload.get("by_icao") or {}),
        "by_local_date": dict(payload.get("by_local_date") or {}),
        "source_files": list(payload.get("source_files") or []),
        "policy": payload.get("policy"),
    }


def city_stats(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("icao") or "").upper()].append(row)
    output: list[Dict[str, Any]] = []
    for icao, group in grouped.items():
        closed = [row for row in group if row.get("is_closed")]
        wins = [row for row in closed if safe_float(row.get("paper_pnl_usd")) > 0]
        losses = [row for row in closed if safe_float(row.get("paper_pnl_usd")) <= 0]
        pending = [row for row in group if not row.get("is_closed")]
        output.append(
            {
                "icao": icao,
                "city": next((row.get("city") for row in group if row.get("city")), icao),
                "orders": len(group),
                "closed": len(closed),
                "wins": len(wins),
                "losses_or_flat": len(losses),
                "pending": len(pending),
                "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd")) for row in closed), 4),
                "entry_min": min((safe_float(row.get("entry_price")) for row in group), default=0.0),
                "entry_max": max((safe_float(row.get("entry_price")) for row in group), default=0.0),
            }
        )
    output.sort(key=lambda row: (-int(row["wins"]), -float(row["paper_pnl_usd"]), str(row["icao"])))
    return output


def current_review_rows(executor_payload: Mapping[str, Any]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    for row in payload_rows(executor_payload):
        if str(row.get("early_executor_decision") or "") != "actionable_shadow":
            continue
        rows.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city") or row.get("icao"),
                "local_date": row.get("local_date"),
                "label": row.get("thermal_core_label"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "candidate_no_price": row.get("candidate_side_price") or row.get("candidate_no_price") or row.get("price"),
                "actual_market_bucket": row.get("actual_market_bucket"),
                "source_audit_status": row.get("source_audit_status"),
                "source_audit_grade": row.get("source_audit_grade"),
                "source_audit_issues": row.get("source_audit_issues"),
                "fresh_age_min": row.get("thermal_core_actual_temp_age_min"),
                "model_spread_c": row.get("model_spread_c"),
                "topology_status": row.get("topology_status"),
                "token_bridge_status": row.get("token_bridge_status"),
                "no_token_id": row.get("no_token_id"),
                "expected_remaining_gain_c": row.get("thermal_core_expected_remaining_gain_c"),
                "quote_review_eligible": row.get("quote_review_eligible"),
                "quote_review_reason": row.get("quote_review_reason"),
                "review_decision": "manual_review_only_not_live",
            }
        )
    rows.sort(key=lambda row: (safe_float(row.get("candidate_no_price"), 1.0), str(row.get("icao"))))
    return rows


def current_review_rows_from_router(router_payload: Mapping[str, Any]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    for row in payload_rows(router_payload):
        permission = str(row.get("permission") or "")
        label = str(row.get("selected_strategy") or "")
        if permission not in {"live_candidate", "manual_review", "shadow", "paper_near_miss"}:
            continue
        if label not in MICRO_LIVE_ALLOWED_LABELS:
            continue
        rows.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city") or row.get("icao"),
                "local_date": row.get("local_date"),
                "label": label,
                "side": row.get("selected_side"),
                "bucket_c": row.get("selected_bucket_c"),
                "candidate_no_price": row.get("selected_price"),
                "actual_market_bucket": None,
                "source_audit_status": None,
                "source_audit_grade": None,
                "source_audit_issues": None,
                "fresh_age_min": None,
                "model_spread_c": None,
                "topology_status": "router_selected",
                "token_bridge_status": "router_selected",
                "no_token_id": "router_selected",
                "expected_remaining_gain_c": None,
                "micro_live_corridor_gate": "pass_manual_review_only" if permission in {"live_candidate", "manual_review", "shadow"} else "blocked",
                "micro_live_corridor_blockers": list(row.get("corridor_blockers") or []),
                "router_permission": permission,
                "router_reason": row.get("reason"),
                "review_decision": "manual_review_only_not_live",
            }
        )
    rows.sort(key=lambda row: (safe_float(row.get("candidate_no_price"), 1.0), str(row.get("icao"))))
    return rows


def degraded_icaos(live_gap_payload: Mapping[str, Any]) -> set[str]:
    return {
        str(row.get("icao") or "").upper()
        for row in payload_rows(live_gap_payload)
        if str(row.get("row_type") or "") == "degraded_city" or str(row.get("status") or "") == "degraded"
    }


def topology_ok(row: Mapping[str, Any]) -> bool:
    status = str(row.get("topology_status") or row.get("token_bridge_status") or "").strip().lower()
    if status in {"", "missing", "fetch_failed", "vanished_or_404", "tokenized_but_closed_or_paused"}:
        return False
    return bool(row.get("no_token_id") or row.get("token_id"))


def current_row_gate_blockers(row: Mapping[str, Any], *, degraded: set[str], city_blocklist: set[str]) -> list[str]:
    blockers: list[str] = []
    icao = str(row.get("icao") or "").upper()
    label = str(row.get("thermal_core_label") or row.get("label") or "")
    if label not in MICRO_LIVE_ALLOWED_LABELS:
        blockers.append(f"label_not_micro_live_allowed:{label or 'missing'}")

    if icao in degraded:
        blockers.append(f"degraded_city:{icao}")
    if icao in city_blocklist:
        blockers.append(f"city_blocklisted:{icao}")

    source_status = str(row.get("source_audit_status") or "").strip().lower()
    source_grade = str(row.get("source_audit_grade") or "").strip().upper()
    source_issues = str(row.get("source_audit_issues") or "")
    if source_status == "critical":
        blockers.append("source_audit_critical")
    if source_grade in {"D", "F"}:
        blockers.append(f"source_audit_grade_{source_grade}")
    for issue in ("source_conflict", "actual_bucket_missing", "actual_bucket_not_scanned"):
        if issue in source_issues:
            blockers.append(f"source_audit_{issue}")

    age = safe_float(row.get("thermal_core_actual_temp_age_min", row.get("fresh_age_min")), -1.0)
    if age < 0:
        blockers.append("missing_source_freshness")
    elif age > MAX_CURRENT_SOURCE_AGE_MIN:
        blockers.append(f"source_stale:{age:.1f}m>{MAX_CURRENT_SOURCE_AGE_MIN:.1f}m")

    spread = safe_float(row.get("model_spread_c"), -1.0)
    if spread < 0:
        blockers.append("missing_model_spread")
    elif spread > MAX_CURRENT_MODEL_SPREAD_C:
        blockers.append(f"model_spread_too_wide:{spread:.2f}c>{MAX_CURRENT_MODEL_SPREAD_C:.2f}c")

    if not topology_ok(row):
        blockers.append("missing_no_token_or_open_topology")
    if row.get("quote_review_eligible") is not None and row.get("quote_review_eligible") is not True:
        reason = str(row.get("quote_review_reason") or "not_eligible")
        blockers.append(f"quote_review_not_eligible:{reason}")

    bucket = safe_float(row.get("bucket_c"), 0.0)
    actual_bucket = safe_float(row.get("actual_market_bucket"), 0.0)
    if bucket <= actual_bucket:
        blockers.append(f"not_upper_bucket:{bucket:g}<={actual_bucket:g}")

    price = safe_float(row.get("candidate_side_price") or row.get("candidate_no_price") or row.get("price"), -1.0)
    if price < MIN_ENTRY_NO:
        blockers.append(f"entry_no_outside_corridor:{price:.3f}")
    elif price <= MAX_ENTRY_NO:
        pass
    elif price <= GOLD_TIER_ENTRY_NO_CAP:
        if age < 0 or age > GOLD_TIER_MAX_SOURCE_AGE_MIN:
            blockers.append(f"gold_tier_source_age:{age:.1f}m>{GOLD_TIER_MAX_SOURCE_AGE_MIN:.1f}m")
        if spread < 0 or spread > GOLD_TIER_MAX_MODEL_SPREAD_C:
            blockers.append(f"gold_tier_model_spread:{spread:.2f}c>{GOLD_TIER_MAX_MODEL_SPREAD_C:.2f}c")
    else:
        blockers.append(f"entry_no_outside_corridor:{price:.3f}")
    return blockers


def build_payload(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    promotion_json: Path = PROMOTION_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    router_json: Path = ROUTER_JSON,
    backfill_summary_json: Path = BACKFILL_SUMMARY_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_json, {})
    integrity_payload = build_integrity_payload(exit_monitor_json=exit_json, generated_at_utc=generated)
    executor_payload = read_json(executor_json, {})
    promotion_payload = read_json(promotion_json, {})
    live_gap_payload = read_json(live_gap_json, {})
    use_router_current_rows = executor_json == EXECUTOR_JSON and router_json.exists()
    router_payload = read_json(router_json, {}) if use_router_current_rows else {}
    backfill_payload = read_json(backfill_summary_json, {})

    exit_summary = exit_payload.get("summary") if isinstance(exit_payload.get("summary"), Mapping) else {}
    executor_summary = executor_payload.get("summary") if isinstance(executor_payload.get("summary"), Mapping) else {}
    promotion = promotion_row(promotion_payload if isinstance(promotion_payload, Mapping) else {})
    rows = [row for row in payload_rows(exit_payload) if str(row.get("strategy") or "") == STRATEGY]
    city_rows = city_stats(rows)
    current_rows = current_review_rows_from_router(router_payload if isinstance(router_payload, Mapping) else {})
    if not current_rows and not use_router_current_rows:
        current_rows = current_review_rows(executor_payload if isinstance(executor_payload, Mapping) else {})
    degraded = degraded_icaos(live_gap_payload if isinstance(live_gap_payload, Mapping) else {})
    city_blocklist = set(DEFAULT_CITY_BLOCKLIST)
    for row in payload_rows(live_gap_payload if isinstance(live_gap_payload, Mapping) else {}):
        if str(row.get("city_blocklisted") or "").lower() in {"1", "true", "yes"}:
            city_blocklist.add(str(row.get("icao") or "").upper())
    current_gate_blockers: dict[str, list[str]] = {}
    for row in current_rows:
        blockers = current_row_gate_blockers(row, degraded=degraded, city_blocklist=city_blocklist)
        row["micro_live_corridor_gate"] = "pass_manual_review_only" if not blockers else "blocked"
        row["micro_live_corridor_blockers"] = blockers
        if blockers:
            current_gate_blockers[str(row.get("icao") or "")] = blockers

    closed = int(exit_summary.get("closed") or 0)
    wins = int(exit_summary.get("wins") or 0)
    pending = int(exit_summary.get("pending") or 0)
    city_count = int(exit_summary.get("city_count") or len(city_rows))
    win_rate = safe_float(exit_summary.get("win_rate_closed"))
    pnl = safe_float(exit_summary.get("paper_pnl_usd"))
    promotion_verdict = str(promotion.get("promotion_verdict") or "")
    ecological_cap_summary = (
        integrity_payload.get("cap_0_08_ecological_strict_fresh_summary")
        if isinstance(integrity_payload.get("cap_0_08_ecological_strict_fresh_summary"), Mapping)
        else {}
    )
    ecological_cap_closed = int(ecological_cap_summary.get("closed") or 0)
    ecological_cap_win_rate = safe_float(ecological_cap_summary.get("win_rate_closed"))
    ecological_cap_losses = int(ecological_cap_summary.get("losses_or_flat") or 0)

    hard_blockers: list[str] = []
    promotion_reason = str(promotion.get("promotion_reason") or "")
    promotion_broad_upper_no_baseline = (
        promotion.get("broad_upper_no_baseline") if isinstance(promotion.get("broad_upper_no_baseline"), Mapping) else {}
    )
    promotion_uses_broad_upper_no_evidence = (
        promotion_verdict == "eligible_for_operator_live_review"
        and bool(promotion_broad_upper_no_baseline)
        and "broad Upper NO evidence supports live review" in promotion_reason
    )
    promotion_waits_only_for_strict_cap = (
        promotion_verdict == "collect_more" and "strict cap 0.08 clean closed sample too small" in promotion_reason
    )
    if promotion_verdict != "eligible_for_operator_live_review" and not promotion_waits_only_for_strict_cap:
        hard_blockers.append(f"promotion_not_eligible:{promotion_verdict or 'missing'}")
    if closed < MIN_REVIEW_CLOSED:
        hard_blockers.append(f"closed_sample_too_small:{closed}<{MIN_REVIEW_CLOSED}")
    if city_count < MIN_REVIEW_CITY_COUNT:
        hard_blockers.append(f"city_count_too_small:{city_count}<{MIN_REVIEW_CITY_COUNT}")
    if win_rate < MIN_REVIEW_WIN_RATE:
        hard_blockers.append(f"win_rate_too_low:{win_rate:.3f}<{MIN_REVIEW_WIN_RATE:.3f}")
    if pnl <= 0:
        hard_blockers.append(f"paper_pnl_not_positive:{pnl:.4f}")
    if ecological_cap_closed < MIN_ECOLOGICAL_CAP_REVIEW_CLOSED and not promotion_uses_broad_upper_no_evidence:
        hard_blockers.append(
            f"ecological_cap0.08_closed_sample_too_small:{ecological_cap_closed}<{MIN_ECOLOGICAL_CAP_REVIEW_CLOSED}"
        )
    if ecological_cap_win_rate < MIN_ECOLOGICAL_CAP_REVIEW_WIN_RATE and not promotion_uses_broad_upper_no_evidence:
        hard_blockers.append(
            f"ecological_cap0.08_win_rate_too_low:{ecological_cap_win_rate:.3f}<"
            f"{MIN_ECOLOGICAL_CAP_REVIEW_WIN_RATE:.3f}"
        )
    if ecological_cap_losses > 0 and not promotion_uses_broad_upper_no_evidence:
        hard_blockers.append(f"ecological_cap0.08_losses_present:{ecological_cap_losses}")
    if current_gate_blockers:
        for icao, blockers in sorted(current_gate_blockers.items()):
            hard_blockers.append(f"current_actionable_gate_blocked:{icao}:" + "|".join(blockers))
    if bool(exit_payload.get("real_polymarket_order_sent")):
        hard_blockers.append("exit_monitor_reports_real_order_sent")
    if bool(exit_payload.get("live_flags_changed")):
        hard_blockers.append("exit_monitor_reports_live_flags_changed")

    review_verdict = "ready_for_manual_micro_live_review_not_auto_live" if not hard_blockers else "blocked_from_micro_live_review"
    exit_status_counts = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    label_counts = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_micro_live_review_package",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "micro_live_enabled": False,
        "real_money_enabled": False,
        "real_money_requires_explicit_confirmation": True,
        "strategy": STRATEGY,
        "review_verdict": review_verdict,
        "hard_blockers": hard_blockers,
        "source_paths": {
            "upper_no_early_exit_monitor": str(exit_json),
            "upper_no_early_executor": str(executor_json),
            "strategy_promotion_audit": str(promotion_json),
            "live_gap_audit": str(live_gap_json),
            "strategy_router": str(router_json),
            "upper_no_early_historical_backfill_summary": str(backfill_summary_json),
        },
        "evidence_summary": {
            "early_orders": int(exit_summary.get("early_orders") or len(rows)),
            "native_or_server_shadow_orders": int(exit_summary.get("early_orders") or len(rows)),
            "historical_backfill_orders": int(backfill_payload.get("rows") or 0),
            "closed": closed,
            "wins": wins,
            "losses_or_flat": int(exit_summary.get("losses_or_flat") or 0),
            "pending": pending,
            "win_rate_closed": win_rate,
            "paper_pnl_usd": pnl,
            "city_count": city_count,
            "target_hits": int(exit_summary.get("target_hits") or 0),
            "stop_hits": int(exit_summary.get("stop_hits") or 0),
            "timeout_exits": int(exit_summary.get("timeout_exits") or 0),
            "by_exit_status": dict(sorted(exit_status_counts.items())),
            "by_label": dict(sorted(label_counts.items())),
            "promotion_verdict": promotion_verdict,
            "promotion_reason": promotion.get("promotion_reason"),
            "broad_upper_no_baseline": dict(promotion_broad_upper_no_baseline),
            "executor_actionable_shadow": int(executor_summary.get("actionable_shadow") or 0),
        },
        "shadow_integrity_summary": {
            "raw_shadow": integrity_payload.get("raw_shadow_summary"),
            "deadline_strict": integrity_payload.get("deadline_strict_summary"),
            "ecological_strict_fresh": integrity_payload.get("ecological_strict_fresh_summary"),
            "cap_0_08_raw": integrity_payload.get("cap_0_08_raw_summary"),
            "cap_0_08_deadline_strict": integrity_payload.get("cap_0_08_deadline_strict_summary"),
            "cap_0_08_ecological_strict_fresh": ecological_cap_summary,
            "issue_summary": integrity_payload.get("issue_summary"),
            "verdict": integrity_payload.get("verdict"),
        },
        "historical_backfill_summary": backfill_summary(backfill_payload if isinstance(backfill_payload, Mapping) else {}),
        "proposed_micro_live_policy": {
            "operator_approval_required": True,
            "auto_promotion_allowed": False,
            "real_money_requires_explicit_confirmation": True,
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
            "expensive_entry_policy": (
                f"NO <= {MAX_ENTRY_NO:.2f} is base micro-live when gates pass; "
                f"{MAX_ENTRY_NO:.2f}..{GOLD_TIER_ENTRY_NO_CAP:.2f} is gold-tier micro-live only "
                f"with source age <= {GOLD_TIER_MAX_SOURCE_AGE_MIN:.0f}m, "
                f"model spread <= {GOLD_TIER_MAX_MODEL_SPREAD_C:.1f}C, "
                f"and max {GOLD_TIER_MAX_TRADES_PER_DAY} trade/day; "
                f"> {RESEARCH_ONLY_ENTRY_NO_CAP:.2f} stays research-only"
            ),
            "stake_usd": PROPOSED_STAKE_USD,
            "max_trades_per_day_range": MICRO_LIVE_MAX_TRADES_PER_DAY_RANGE,
            "max_trades_per_day": PROPOSED_MAX_TRADES_PER_DAY,
            "max_open_trades": PROPOSED_MAX_OPEN_TRADES,
            "max_trades_per_city_day": PROPOSED_MAX_TRADES_PER_CITY_DAY,
            "daily_loss_stop_usd": PROPOSED_DAILY_LOSS_STOP_USD,
            "target_exit_no_price": TARGET_EXIT_NO,
            "stop_exit_no_price": STOP_EXIT_NO,
            "timeout_minutes": TIMEOUT_MINUTES,
            "city_blocklist": sorted(city for city in city_blocklist if city),
            "hard_required_gates": [
                f"source freshness <= {MAX_CURRENT_SOURCE_AGE_MIN:.0f} minutes",
                "source_audit_status != critical and source_audit_grade not in D/F",
                "no hard source_conflict/actual_bucket_missing/actual_bucket_not_scanned",
                "actual bucket scanned and bucket > actual_market_bucket",
                "fresh NO token and open child-market/topology present",
                f"model spread <= {MAX_CURRENT_MODEL_SPREAD_C:.1f}C",
                (
                    f"ecological cap {MAX_ENTRY_NO:.2f} evidence >= {MIN_ECOLOGICAL_CAP_REVIEW_CLOSED} closed "
                    f"and win rate >= {MIN_ECOLOGICAL_CAP_REVIEW_WIN_RATE:.0%}, "
                    "or broad Upper NO baseline is accepted by promotion audit"
                ),
                (
                    f"gold tier {MAX_ENTRY_NO:.2f}..{GOLD_TIER_ENTRY_NO_CAP:.2f} requires "
                    f"source <= {GOLD_TIER_MAX_SOURCE_AGE_MIN:.0f}m and spread <= {GOLD_TIER_MAX_MODEL_SPREAD_C:.1f}C"
                ),
                "city not degraded and not in city_blocklist",
                "$1 stake only",
                "max 1-2 trades/day and max 1 open trade",
                "existing auto-bot/live safeguards still pass",
            ],
        },
        "micro_live_corridor": {
            "status": review_verdict,
            "enabled": False,
            "real_money_enabled": False,
            "real_money_requires_explicit_confirmation": True,
            "prepared_for_manual_review": not hard_blockers,
            "shadow_reference": {
                "total": int(exit_summary.get("early_orders") or len(rows)),
                "native_or_server_shadow_orders": int(exit_summary.get("early_orders") or len(rows)),
                "historical_backfill_orders": int(backfill_payload.get("rows") or 0),
                "closed": closed,
                "wins": wins,
                "losses_or_flat": int(exit_summary.get("losses_or_flat") or 0),
                "pending": pending,
            },
        },
        "city_rows": city_rows,
        "current_review_rows": current_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    evidence = payload.get("evidence_summary") if isinstance(payload.get("evidence_summary"), Mapping) else {}
    backfill = payload.get("historical_backfill_summary") if isinstance(payload.get("historical_backfill_summary"), Mapping) else {}
    policy = payload.get("proposed_micro_live_policy") if isinstance(payload.get("proposed_micro_live_policy"), Mapping) else {}
    integrity = payload.get("shadow_integrity_summary") if isinstance(payload.get("shadow_integrity_summary"), Mapping) else {}
    blockers = payload.get("hard_blockers") if isinstance(payload.get("hard_blockers"), list) else []
    raw_integrity = integrity.get("raw_shadow") if isinstance(integrity.get("raw_shadow"), Mapping) else {}
    eco_cap = (
        integrity.get("cap_0_08_ecological_strict_fresh")
        if isinstance(integrity.get("cap_0_08_ecological_strict_fresh"), Mapping)
        else {}
    )
    issue_summary = integrity.get("issue_summary") if isinstance(integrity.get("issue_summary"), Mapping) else {}
    lines = [
        "# Upper-Bucket NO Early Micro-Live Review Package",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only package. No orders, no live flags, no micro-live entries.",
        "",
        "## Verdict",
        "",
        f"- Review verdict: **{payload.get('review_verdict')}**",
        f"- Micro-live enabled: **{payload.get('micro_live_enabled')}**",
        f"- Real-money enabled: **{payload.get('real_money_enabled')}**",
        f"- Explicit confirmation required: **{payload.get('real_money_requires_explicit_confirmation')}**",
        f"- Real orders sent: **{payload.get('real_polymarket_order_sent')}**",
        f"- Live flags changed: **{payload.get('live_flags_changed')}**",
        f"- Hard blockers: `{blockers}`",
        "",
        "## Evidence",
        "",
        f"- Orders / closed / pending: **{evidence.get('early_orders')} / {evidence.get('closed')} / {evidence.get('pending')}**",
        f"- Historical backfill rows: **{backfill.get('rows')}** (separate, not native executor history)",
        f"- Wins / losses-or-flat: **{evidence.get('wins')} / {evidence.get('losses_or_flat')}**",
        f"- Win rate: **{evidence.get('win_rate_closed')}**",
        f"- Paper PnL: **{evidence.get('paper_pnl_usd')}**",
        f"- Cities: **{evidence.get('city_count')}**",
        f"- Exits: target={evidence.get('target_hits')} stop={evidence.get('stop_hits')} timeout={evidence.get('timeout_exits')}",
        f"- Promotion verdict: **{evidence.get('promotion_verdict')}** — {evidence.get('promotion_reason')}",
        "",
        "## Shadow Integrity",
        "",
        f"- Raw shadow wins/losses: **{raw_integrity.get('wins')} / {raw_integrity.get('losses_or_flat')}** "
        f"from **{raw_integrity.get('rows')}** rows",
        f"- Cap 0.08 strict+fresh wins/losses: **{eco_cap.get('wins')} / {eco_cap.get('losses_or_flat')}** "
        f"from **{eco_cap.get('rows')}** rows",
        f"- Integrity issues: `{issue_summary}`",
        "",
        "## Proposed Limits",
        "",
        f"- Stake: **${policy.get('stake_usd')}**",
        f"- Max trades/day: **{policy.get('max_trades_per_day')}** (corridor range {policy.get('max_trades_per_day_range')})",
        f"- Max open trades: **{policy.get('max_open_trades')}**",
        f"- Max trades per city/day: **{policy.get('max_trades_per_city_day')}**",
        f"- Daily loss stop: **${policy.get('daily_loss_stop_usd')}**",
        f"- Entry NO: **{policy.get('entry_no_price_min')}..{policy.get('entry_no_price_max')}**",
        f"- Target/stop/timeout: **{policy.get('target_exit_no_price')} / {policy.get('stop_exit_no_price')} / {policy.get('timeout_minutes')}m**",
        "",
        "## Hard Gates",
        "",
    ]
    for gate in policy.get("hard_required_gates", []):
        lines.append(f"- {gate}")
    lines.extend(
        [
            "",
            "## Current Actionable Shadow Rows",
            "",
            "| City | ICAO | Label | Side | Bucket | NO price | Gate | Blockers | Action |",
            "|---|---|---|---|---:|---:|---|---|---|",
        ]
    )
    current_rows = payload.get("current_review_rows") if isinstance(payload.get("current_review_rows"), list) else []
    if not current_rows:
        lines.append("| - | - | - | - | - | - | - | - | No current actionable rows |")
    for row in current_rows:
        lines.append(
            f"| {row.get('city')} | `{row.get('icao')}` | {row.get('label')} | {row.get('side')} | "
            f"{row.get('bucket_c')} | {row.get('candidate_no_price')} | "
            f"{row.get('micro_live_corridor_gate')} | {row.get('micro_live_corridor_blockers')} | "
            f"{row.get('review_decision')} |"
        )
    lines.extend(
        [
            "",
            "## Evidence By City",
            "",
            "| City | ICAO | Orders | Closed | W/L/P | PnL | Entry range |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("city_rows", []):
        lines.append(
            f"| {row.get('city')} | `{row.get('icao')}` | {row.get('orders')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | {row.get('paper_pnl_usd')} | "
            f"{row.get('entry_min'):.3f}..{row.get('entry_max'):.3f} |"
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
    rows = payload.get("current_review_rows") if isinstance(payload.get("current_review_rows"), list) else []
    write_csv(
        output_csv,
        rows,
        [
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
            "micro_live_corridor_gate",
            "micro_live_corridor_blockers",
            "expected_remaining_gain_c",
            "review_decision",
        ],
    )


def run_thermal_core_upper_no_micro_live_review_package(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    promotion_json: Path = PROMOTION_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    router_json: Path = ROUTER_JSON,
    backfill_summary_json: Path = BACKFILL_SUMMARY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        router_json=router_json,
        backfill_summary_json=backfill_summary_json,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_micro_live_review_package()
    evidence = payload.get("evidence_summary") if isinstance(payload.get("evidence_summary"), Mapping) else {}
    print(
        "thermal_core_upper_no_micro_live_review_package "
        f"verdict={payload.get('review_verdict')} "
        f"closed={evidence.get('closed')} "
        f"wins={evidence.get('wins')} "
        f"pnl={evidence.get('paper_pnl_usd')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
