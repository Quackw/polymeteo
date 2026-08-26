#!/usr/bin/env python3
"""Generate shadow candidates from the thermal core.

This is the missing bridge between "the physics looks interesting" and
"the operator/learning system has a concrete bucket to review".  It never
places orders and does not touch live flags.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import (  # noqa: E402
    DAY_STATE_JSON,
    DRY_RUN_FEATURE_LOG_JSONL,
    SETTLEMENT_SOURCE_AUDIT_JSON,
    attach_settlement_source_context,
    build_thermal_core_snapshot_from_rows,
    infer_market_unit,
    market_bucket_for_c,
    parse_utc,
    read_json,
    settlement_source_rows_by_key,
    safe_float,
)
from scripts.thermal_core_candidate_market import (  # noqa: E402,F401
    align_bucket_to_market_rows,
    bucket_label_matches,
    bucket_label_values,
    display_bucket,
    latest_market_rows,
    market_edge_pp,
    row_time,
    yes_price,
)
from scripts.thermal_core_candidate_outputs import render_markdown, write_json  # noqa: E402,F401
from scripts.thermal_core_candidate_io import (  # noqa: E402,F401
    current_market_local_date,
    grouped_current_feature_rows,
    now_utc,
    read_recent_jsonl,
)
from scripts.thermal_core_candidate_predicates import (  # noqa: E402,F401
    CONFIRMED_LAG_MIN_LOWER_NEIGHBOR_YES,
    CONFIRMED_LAG_MIN_UPPER_NEIGHBOR_YES,
    PRE_PEAK_SOURCE_OPPORTUNITY_CLASSES,
    PRE_PEAK_STALL_MAX_WARM60_C_H,
    PRE_PEAK_STALL_MIN_YES,
    PRINTED_BUCKET_MARKET_LAG_MAX_ENTRY_YES,
    SOURCE_BRIDGE_HARD_ISSUES,
    YES_LADDER_HOT_MAX_ENTRY_YES,
    candidate_identity,
    local_hour,
    post_peak_upper_no_setup,
    pre_peak_stall_setup,
    snapshot_from_source_opportunity,
    source_blocked,
)


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.md"
SOURCE_THERMAL_MOVEMENT_JSON = BASE_DIR / "reports" / "analysis" / "source_thermal_movement_audit.json"
DEFAULT_MAX_ROWS_PER_CLASS = 16
DEFAULT_MAX_FEATURE_LOG_ROWS = 12000
MAX_MARKET_ODDS_STALENESS = timedelta(hours=2)
EXTREME_STRATEGY_PRICE_FLOOR = 0.01
EXTREME_STRATEGY_PRICE_CEIL = 0.99
MONTH_SLUGS = {
    "january": "01",
    "february": "02",
    "march": "03",
    "april": "04",
    "may": "05",
    "june": "06",
    "july": "07",
    "august": "08",
    "september": "09",
    "october": "10",
    "november": "11",
    "december": "12",
}


def candidate_price_quality(price: float) -> tuple[str, str | None]:
    if price <= EXTREME_STRATEGY_PRICE_FLOOR or price >= EXTREME_STRATEGY_PRICE_CEIL:
        return "untrusted", "untrusted_extreme_thermal_core_strategy_price"
    return "trusted", None


def event_url_local_date(url: Any) -> str | None:
    text = str(url or "").strip().lower()
    if not text:
        return None
    marker = "-on-"
    if marker not in text:
        return None
    tail = text.rsplit(marker, 1)[-1].strip("/")
    parts = tail.split("-")
    if len(parts) < 3:
        return None
    month = MONTH_SLUGS.get(parts[0])
    day = parts[1]
    year = parts[2]
    if month is None or not day.isdigit() or not year.isdigit() or len(year) != 4:
        return None
    return f"{year}-{month}-{int(day):02d}"


def row_market_local_date(row: Mapping[str, Any]) -> str | None:
    for key in ("target_local_date", "local_date", "market_local_date"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    for key in ("polymarket_url", "event_url", "market_url"):
        parsed = event_url_local_date(row.get(key))
        if parsed:
            return parsed
    return None


def odds_updated_at(row: Mapping[str, Any]) -> datetime | None:
    for key in ("market_odds_updated_at", "odds_updated_at", "quote_updated_at_utc", "cache_timestamp_utc"):
        parsed = parse_utc(row.get(key))
        if parsed is not None:
            return parsed
    return None


def market_row_is_current_for_candidate(row: Mapping[str, Any], *, local_date: str) -> bool:
    row_date = row_market_local_date(row)
    if row_date and row_date != local_date:
        return False
    event_date = None
    for key in ("polymarket_url", "event_url", "market_url"):
        event_date = event_url_local_date(row.get(key))
        if event_date:
            break
    if event_date and event_date != local_date:
        return False
    quote_time = row_time(row)
    updated_at = odds_updated_at(row)
    if updated_at is not None and quote_time != datetime.min.replace(tzinfo=timezone.utc):
        if quote_time - updated_at > MAX_MARKET_ODDS_STALENESS:
            return False
    return True


def candidate_common(
    *,
    icao: str,
    local_date: str,
    city: Any,
    bucket: float,
    side: str,
    yes: float,
    snapshot: Mapping[str, Any],
    source_row: Mapping[str, Any],
    label: str,
    reason: str,
    priority_score: float,
    confidence: str = "medium",
) -> Dict[str, Any]:
    unit = infer_market_unit(icao, bucket)
    no_price = round(1.0 - yes, 6)
    actual_market_bucket = snapshot.get("thermal_core_actual_market_bucket")
    if actual_market_bucket is None:
        actual_market_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_day_max_c")), unit)
    current_market_bucket = snapshot.get("thermal_core_current_market_bucket")
    if current_market_bucket is None:
        current_market_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_current_c")), unit)
    candidate_side_price = no_price if side == "NO" else round(yes, 6)
    price_trust_status, price_untrusted_reason = candidate_price_quality(candidate_side_price)
    return {
        "icao": icao,
        "city": city or icao,
        "local_date": local_date,
        "bucket_c": bucket,
        "bucket_unit": unit,
        "market_unit": unit,
        "actual_market_bucket": actual_market_bucket,
        "current_market_bucket": current_market_bucket,
        "side": side,
        "operator_action": f"THERMAL CORE {label}",
        "confidence": confidence,
        "priority": "high" if priority_score >= 55 else "medium",
        "priority_score": round(priority_score, 3),
        "rule_match": f"thermal_core_{label}",
        "rule_beneficial_rate": None,
        "window_type": "thermal_core",
        "regime": snapshot.get("thermal_core_class"),
        "yes_probability": round(yes, 6),
        "no_price": no_price,
        "price": candidate_side_price,
        "candidate_yes_price": round(yes, 6),
        "candidate_no_price": no_price,
        "candidate_side_price": candidate_side_price,
        "candidate_price_trust_status": price_trust_status,
        "candidate_price_untrusted_reason": price_untrusted_reason,
        "thermal_core_price_quality": price_trust_status,
        "thermal_core_price_quality_reason": price_untrusted_reason,
        "candidate_market_price_timestamp_utc": source_row.get("timestamp_utc") or source_row.get("generated_at_utc"),
        "candidate_contract_label": source_row.get("contract_label"),
        "edge_pct": market_edge_pp(source_row, side),
        "city_status": "thermal_core_candidate",
        "trust_level": "medium",
        "strategy": "thermal_core_candidate_generator",
        "strategy_code": f"THERMAL_CORE_{label}",
        "shadow_closeout_side": side,
        "scanner_live_eligible": False,
        "scanner_block_reason": "thermal_core_shadow_until_quote_and_closeout_review",
        "no_auto_execution": True,
        "source": "thermal_core_candidate_generator",
        "source_timestamp_utc": source_row.get("timestamp_utc") or source_row.get("generated_at_utc"),
        "thermal_core_label": label,
        "thermal_core_trade_permission": "shadow_priority",
        "thermal_core_reason": reason,
        "thermal_core_class": snapshot.get("thermal_core_class"),
        "thermal_core_points": snapshot.get("thermal_core_points"),
        "thermal_core_current_c": snapshot.get("thermal_core_current_c"),
        "thermal_core_latest_utc": snapshot.get("thermal_core_latest_utc"),
        "thermal_core_actual_temp_age_min": snapshot.get("thermal_core_actual_temp_age_min"),
        "thermal_core_freshness_status": snapshot.get("thermal_core_freshness_status"),
        "thermal_core_fresh_for_live": snapshot.get("thermal_core_fresh_for_live"),
        "thermal_core_city_passport_status": snapshot.get("thermal_core_city_passport_status"),
        "thermal_core_day_max_c": snapshot.get("thermal_core_day_max_c"),
        "thermal_core_raw_actual_market_bucket": snapshot.get("thermal_core_raw_actual_market_bucket"),
        "thermal_core_raw_current_market_bucket": snapshot.get("thermal_core_raw_current_market_bucket"),
        "thermal_core_peak_local": snapshot.get("thermal_core_peak_local"),
        "thermal_core_peak_hour": snapshot.get("thermal_core_peak_hour"),
        "thermal_core_post_peak_stall_h": snapshot.get("thermal_core_post_peak_stall_h"),
        "thermal_core_warm_rate_30m_c_h": snapshot.get("thermal_core_warm_rate_30m_c_h"),
        "thermal_core_warm_rate_60m_c_h": snapshot.get("thermal_core_warm_rate_60m_c_h"),
        "thermal_core_warm_rate_120m_c_h": snapshot.get("thermal_core_warm_rate_120m_c_h"),
        "thermal_core_expected_remaining_gain_c": snapshot.get("thermal_core_expected_remaining_gain_c"),
        "thermal_core_source_risk": snapshot.get("thermal_core_source_risk"),
        "reason": reason,
        "polymarket_url": source_row.get("polymarket_url"),
    }


def source_opportunity_candidates(
    source_rows: Sequence[Mapping[str, Any]],
    *,
    current: Optional[datetime] = None,
    enforce_current_date: bool = False,
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    current_dt = current or datetime.now(timezone.utc)
    for row in source_rows:
        opportunity_class = str(row.get("opportunity_class") or "")
        if opportunity_class not in {"post_peak_upper_NO_candidate", *PRE_PEAK_SOURCE_OPPORTUNITY_CLASSES}:
            continue
        issues = {str(issue) for issue in (row.get("issues") or [])}
        if issues & SOURCE_BRIDGE_HARD_ISSUES:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        bucket = safe_float(row.get("upper_yes_bucket"))
        yes = safe_float(row.get("upper_yes_max"))
        if not icao or not local_date or bucket is None or yes is None:
            continue
        if enforce_current_date:
            today = current_market_local_date(icao, current=current_dt)
            if today and local_date != today:
                continue
        snapshot = snapshot_from_source_opportunity(row)
        if "forecast_conflict" in issues and "source_conflict" not in issues:
            thermal_class = str(snapshot.get("thermal_core_class") or "")
            snapshot["thermal_core_class"] = thermal_class.replace("source_conflict", "forecast_conflict")
        source_row = {
            "icao": icao,
            "city": row.get("city"),
            "target_local_date": local_date,
            "strike_c": bucket,
            "market_prob": yes,
            "timestamp_utc": row.get("upper_yes_source_timestamp_utc"),
            "polymarket_url": row.get("polymarket_url"),
        }
        unit = infer_market_unit(icao, bucket)
        pre_peak_strength = None
        if opportunity_class in PRE_PEAK_SOURCE_OPPORTUNITY_CLASSES:
            is_watch = opportunity_class == "pre_peak_stall_upper_NO_watch"
            pre_peak_strength = "watch" if is_watch else "candidate"
            label = "pre_peak_stall_upper_NO"
            reason = (
                f"source movement audit: {'early watch' if is_watch else 'pre-peak stall'} says upper bucket "
                f"{bucket:g}{unit} may be overpriced before repricing; actual bucket is "
                f"{row.get('actual_bucket')}{unit}, YES={yes:.3f}"
            )
            priority_score = max(24.0, yes * 100.0 - (8.0 if is_watch else 0.0))
        else:
            label = "post_peak_upper_NO"
            reason = (
                f"source movement audit: post-peak upper bucket {bucket:g}{unit} still has "
                f"YES={yes:.3f}; actual bucket is {row.get('actual_bucket')}{unit}"
            )
            priority_score = max(45.0, yes * 100.0)
        candidates.append(
            candidate_common(
                icao=icao,
                local_date=local_date,
                city=row.get("city") or icao,
                bucket=float(bucket),
                side="NO",
                yes=yes,
                snapshot=snapshot,
                source_row=source_row,
                label=label,
                reason=reason,
                priority_score=priority_score,
                confidence="medium",
            )
            | {
                "thermal_core_source_bridge": True,
                "thermal_core_source_opportunity_class": row.get("opportunity_class"),
                "thermal_core_source_bridge_warnings": sorted(issues),
                "thermal_core_pre_peak_stall_strength": pre_peak_strength,
                "thermal_core_upper_neighbor_bucket": bucket,
                "thermal_core_upper_neighbor_yes_probability": round(yes, 6),
                "thermal_core_forced_upper_no_quote_scan": True,
            }
        )
    return candidates


def sort_and_limit_candidates(
    rows: Sequence[Mapping[str, Any]],
    *,
    max_rows_per_class: int,
) -> List[Dict[str, Any]]:
    ordered = sorted(
        [dict(row) for row in rows],
        key=lambda row: (
            {
                "post_peak_upper_NO": 0,
                "pre_peak_stall_upper_NO": 1,
                "yes_ladder_hot": 2,
                "printed_bucket_market_lag": 3,
                "confirmed_bucket_lag": 4,
                "fast_warm_breakout": 5,
            }.get(str(row.get("thermal_core_label") or ""), 9),
            -float(row.get("priority_score") or 0.0),
            str(row.get("icao") or ""),
        ),
    )
    by_class_count: Dict[str, int] = defaultdict(int)
    output: List[Dict[str, Any]] = []
    for row in ordered:
        label = str(row.get("thermal_core_label") or "")
        if by_class_count[label] >= max_rows_per_class:
            continue
        by_class_count[label] += 1
        output.append(row)
    return output


def build_city_candidates(
    *,
    icao: str,
    local_date: str,
    rows: Sequence[Mapping[str, Any]],
    day_state_json: Path = DAY_STATE_JSON,
    current: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    snapshot = build_thermal_core_snapshot_from_rows(
        icao=icao,
        local_date=local_date,
        rows=rows,
        day_state_json=day_state_json,
        now=current,
    )
    if not snapshot.get("thermal_core_available") or source_blocked(snapshot):
        return []

    market_rows = [
        row
        for row in latest_market_rows(rows)
        if market_row_is_current_for_candidate(row, local_date=local_date)
    ]
    if not market_rows:
        unit = infer_market_unit(icao, None)
        actual_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_day_max_c")), unit)
        if actual_bucket is None:
            return []
        source_row = {
            "icao": icao,
            "city": icao,
            "target_local_date": local_date,
            "strike_c": float(actual_bucket),
            "market_prob": 0.5,
            "timestamp_utc": snapshot.get("thermal_core_latest_utc"),
        }
        return [
            candidate_common(
                icao=icao,
                local_date=local_date,
                city=icao,
                bucket=float(actual_bucket),
                side="YES",
                yes=0.5,
                snapshot=snapshot,
                source_row=source_row,
                label="confirmed_bucket_lag",
                reason=(
                    f"thermal core: actual bucket {actual_bucket}{unit} is printed but no dry-run quote "
                    "rows exist; forcing an exact-bucket quote check"
                ),
                priority_score=12.0,
            )
            | {"thermal_core_forced_actual_bucket_quote_scan": True}
        ]

    unit = infer_market_unit(icao, next((row.get("strike_c") for row in market_rows), None))
    raw_actual_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_day_max_c")), unit)
    raw_current_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_current_c")), unit)
    actual_bucket = align_bucket_to_market_rows(raw_actual_bucket, market_rows)
    current_bucket = align_bucket_to_market_rows(raw_current_bucket, market_rows)
    snapshot = dict(snapshot)
    snapshot["thermal_core_raw_actual_market_bucket"] = raw_actual_bucket
    snapshot["thermal_core_raw_current_market_bucket"] = raw_current_bucket
    snapshot["thermal_core_actual_market_bucket"] = actual_bucket
    snapshot["thermal_core_current_market_bucket"] = current_bucket
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    warm60 = safe_float(snapshot.get("thermal_core_warm_rate_60m_c_h")) or 0.0
    pre_peak_stall = pre_peak_stall_setup(snapshot)
    city = next((row.get("city") for row in market_rows if row.get("city")), icao)
    market_by_bucket: Dict[int, Mapping[str, Any]] = {}
    for market_row in market_rows:
        strike = safe_float(market_row.get("strike_c"))
        if strike is None:
            continue
        market_by_bucket[int(round(strike))] = market_row
    candidates: List[Dict[str, Any]] = []

    if actual_bucket is not None and actual_bucket not in market_by_bucket:
        upper_items = sorted((bucket, row) for bucket, row in market_by_bucket.items() if bucket > actual_bucket)
        upper_bucket, upper_row = upper_items[0] if upper_items else (None, market_rows[0] if market_rows else {})
        upper_yes = yes_price(upper_row or {})
        source_row = dict(upper_row or {})
        source_row.update(
            {
                "strike_c": float(actual_bucket),
                "market_prob": 0.5,
                "timestamp_utc": source_row.get("timestamp_utc")
                or source_row.get("generated_at_utc")
                or snapshot.get("thermal_core_latest_utc"),
            }
        )
        reason_suffix = (
            f"nearest upper {upper_bucket}{unit} YES={upper_yes:.3f}"
            if upper_bucket is not None and upper_yes is not None
            else "no usable upper-neighbor quote in dry-run scan"
        )
        candidate = candidate_common(
            icao=icao,
            local_date=local_date,
            city=city,
            bucket=float(actual_bucket),
            side="YES",
            yes=0.5,
            snapshot=snapshot,
            source_row=source_row,
            label="confirmed_bucket_lag",
            reason=(
                f"thermal core: actual bucket {actual_bucket}{unit} is printed but absent from "
                f"the dry-run quote scan; forcing an exact-bucket quote check, {reason_suffix}"
            ),
            priority_score=15.0 + (upper_yes or 0.0) * 20.0,
        )
        candidate.update(
            {
                "thermal_core_upper_neighbor_bucket": upper_bucket,
                "thermal_core_upper_neighbor_yes_probability": round(upper_yes, 6) if upper_yes is not None else None,
                "thermal_core_upper_neighbor_source_timestamp_utc": (
                    upper_row.get("timestamp_utc") if isinstance(upper_row, Mapping) else None
                ),
                "thermal_core_upper_neighbor_overpriced": (
                    upper_yes is not None and upper_yes >= CONFIRMED_LAG_MIN_UPPER_NEIGHBOR_YES
                ),
                "thermal_core_forced_actual_bucket_quote_scan": True,
            }
        )
        candidates.append(candidate)

    for row in market_rows:
        strike = safe_float(row.get("strike_c"))
        yes = yes_price(row)
        if strike is None or yes is None:
            continue
        strike_bucket = int(round(strike))

        if actual_bucket is not None and strike_bucket == actual_bucket and yes <= 0.55:
            upper_row = market_by_bucket.get(strike_bucket + 1)
            upper_yes = yes_price(upper_row or {})
            lower_row = market_by_bucket.get(strike_bucket - 1)
            lower_yes = yes_price(lower_row or {})
            upper_overpriced = upper_yes is not None and upper_yes >= CONFIRMED_LAG_MIN_UPPER_NEIGHBOR_YES
            lower_overpriced = lower_yes is not None and lower_yes >= CONFIRMED_LAG_MIN_LOWER_NEIGHBOR_YES
            if upper_overpriced or lower_overpriced:
                lag_direction = "from_above" if upper_overpriced else "from_below"
                neighbor_scores = [
                    value
                    for value in (
                        (upper_yes or 0.0) * 20.0 if upper_overpriced else None,
                        (lower_yes or 0.0) * 20.0 if lower_overpriced else None,
                    )
                    if value is not None
                ]
                neighbor_reason = []
                if upper_yes is not None:
                    neighbor_reason.append(f"upper neighbor YES={upper_yes:.3f}")
                if lower_yes is not None:
                    neighbor_reason.append(f"lower neighbor YES={lower_yes:.3f}")
                candidate = candidate_common(
                    icao=icao,
                    local_date=local_date,
                    city=city,
                    bucket=strike,
                    side="YES",
                    yes=yes,
                    snapshot=snapshot,
                    source_row=row,
                    label="confirmed_bucket_lag",
                    reason=(
                        f"thermal core: actual bucket {actual_bucket}{unit} is already printed, "
                        f"YES is still {yes:.3f}, {', '.join(neighbor_reason)}"
                    ),
                    priority_score=(0.55 - yes) * 100.0 + max(neighbor_scores or [0.0]),
                )
                candidate.update(
                    {
                        "thermal_core_upper_neighbor_bucket": strike_bucket + 1,
                        "thermal_core_upper_neighbor_yes_probability": round(upper_yes, 6)
                        if upper_yes is not None
                        else None,
                        "thermal_core_upper_neighbor_source_timestamp_utc": (
                            upper_row.get("timestamp_utc") if isinstance(upper_row, Mapping) else None
                        ),
                        "thermal_core_upper_neighbor_overpriced": upper_overpriced,
                        "thermal_core_lower_neighbor_bucket": strike_bucket - 1,
                        "thermal_core_lower_neighbor_yes_probability": round(lower_yes, 6)
                        if lower_yes is not None
                        else None,
                        "thermal_core_lower_neighbor_source_timestamp_utc": (
                            lower_row.get("timestamp_utc") if isinstance(lower_row, Mapping) else None
                        ),
                        "thermal_core_lower_neighbor_overpriced": lower_overpriced,
                        "thermal_core_confirmed_lag_direction": lag_direction,
                    }
                )
                candidates.append(candidate)

        touched_bucket = (
            actual_bucket is not None
            and current_bucket is not None
            and strike_bucket == actual_bucket
            and strike_bucket <= current_bucket
        )
        if touched_bucket and yes <= PRINTED_BUCKET_MARKET_LAG_MAX_ENTRY_YES:
            candidates.append(
                candidate_common(
                    icao=icao,
                    local_date=local_date,
                    city=city,
                    bucket=strike,
                    side="YES",
                    yes=yes,
                    snapshot=snapshot,
                    source_row=row,
                    label="printed_bucket_market_lag",
                    reason=(
                        f"thermal core: printed bucket {display_bucket(strike_bucket, unit, market_rows)} is still cheap at "
                        f"YES={yes:.3f}; this is the Paris/Shanghai/Warsaw market-lag setup"
                    ),
                    priority_score=(PRINTED_BUCKET_MARKET_LAG_MAX_ENTRY_YES - yes) * 120.0
                    + max(0.0, warm60) * 3.0
                    + 35.0,
                    confidence="medium",
                )
                | {
                    "printed_bucket_market_lag": True,
                    "printed_bucket_exit_required": True,
                    "printed_bucket_trade_mode": "market_lag_repricing",
                    "hold_to_settlement_allowed": False,
                    "thermal_core_lesson_source": "operator_lessons_paris_shanghai_warsaw_austin_milan_helsinki",
                    "thermal_core_bucket_display": display_bucket(strike_bucket, unit, market_rows),
                }
            )

        if touched_bucket and yes <= YES_LADDER_HOT_MAX_ENTRY_YES:
            candidates.append(
                candidate_common(
                    icao=icao,
                    local_date=local_date,
                    city=city,
                    bucket=strike,
                    side="YES",
                    yes=yes,
                    snapshot=snapshot,
                    source_row=row,
                    label="yes_ladder_hot",
                    reason=(
                        f"thermal core: touched/printed bucket {strike_bucket}{unit} is still priced "
                        f"at YES={yes:.3f}; this is a YES ladder/repricing setup, not live hold"
                    ),
                    priority_score=(YES_LADDER_HOT_MAX_ENTRY_YES - yes) * 100.0
                    + max(0.0, warm60) * 4.0
                    + 20.0,
                    confidence="medium",
                )
                | {
                    "yes_ladder_trade_mode": "touched_bucket_repricing",
                    "yes_ladder_exit_required": True,
                    "hold_to_settlement_allowed": False,
                    "thermal_core_yes_ladder_hot": True,
                }
            )

        if actual_bucket is not None and strike_bucket > actual_bucket and yes >= 0.30:
            post_peak = post_peak_upper_no_setup(snapshot)
            if post_peak:
                candidates.append(
                    candidate_common(
                        icao=icao,
                        local_date=local_date,
                        city=city,
                        bucket=strike,
                        side="NO",
                        yes=yes,
                        snapshot=snapshot,
                        source_row=row,
                        label="post_peak_upper_NO",
                        reason=(
                            f"thermal core: peak/stall says upper bucket {strike:g}{unit} is overpriced; "
                            f"actual bucket is {actual_bucket}{unit}, YES={yes:.3f}"
                        ),
                        priority_score=yes * 100.0,
                        )
                    )

        if (
            actual_bucket is not None
            and strike_bucket > actual_bucket
            and pre_peak_stall
            and yes >= PRE_PEAK_STALL_MIN_YES
        ):
            candidates.append(
                candidate_common(
                    icao=icao,
                    local_date=local_date,
                    city=city,
                    bucket=strike,
                    side="NO",
                    yes=yes,
                    snapshot=snapshot,
                    source_row=row,
                    label="pre_peak_stall_upper_NO",
                    reason=(
                        f"thermal core: warming is stalling before confirmed peak; "
                        f"upper bucket {strike:g}{unit} still has YES={yes:.3f}"
                    ),
                    priority_score=yes * 100.0
                    + max(0.0, PRE_PEAK_STALL_MAX_WARM60_C_H - warm60) * 12.0,
                    confidence="medium",
                )
            )

        if (
            current_bucket is not None
            and strike_bucket > current_bucket
            and warm60 >= 3.0
            and "post_peak_stall" not in thermal_class
            and yes <= 0.35
        ):
            candidates.append(
                candidate_common(
                    icao=icao,
                    local_date=local_date,
                    city=city,
                    bucket=strike,
                    side="YES",
                    yes=yes,
                    snapshot=snapshot,
                    source_row=row,
                    label="fast_warm_breakout",
                    reason=(
                        f"thermal core: fast warming {warm60:.2f}C/h with room to next bucket "
                        f"{strike:g}{unit}; YES={yes:.3f}"
                    ),
                    priority_score=(0.35 - yes) * 100.0 + warm60 * 5.0,
                )
            )

    deduped: Dict[Tuple[str, str, float, str, str], Dict[str, Any]] = {}
    for candidate in candidates:
        key = candidate_identity(candidate)
        previous = deduped.get(key)
        if previous is None or float(candidate.get("priority_score") or 0.0) > float(previous.get("priority_score") or 0.0):
            deduped[key] = candidate
    return sorted(deduped.values(), key=lambda row: -float(row.get("priority_score") or 0.0))


def build_candidates(
    *,
    feature_rows: Sequence[Mapping[str, Any]],
    day_state_json: Path = DAY_STATE_JSON,
    current: Optional[datetime] = None,
    max_rows_per_class: int = DEFAULT_MAX_ROWS_PER_CLASS,
) -> List[Dict[str, Any]]:
    current_dt = current or datetime.now(timezone.utc)
    grouped = grouped_current_feature_rows(feature_rows, current=current_dt)
    by_class_count: Dict[str, int] = defaultdict(int)
    output: List[Dict[str, Any]] = []
    for (icao, local_date), rows in sorted(grouped.items()):
        for candidate in build_city_candidates(
            icao=icao,
            local_date=local_date,
            rows=rows,
            day_state_json=day_state_json,
            current=current_dt,
        ):
            label = str(candidate.get("thermal_core_label") or "")
            if by_class_count[label] >= max_rows_per_class:
                continue
            by_class_count[label] += 1
            output.append(candidate)
    return sort_and_limit_candidates(output, max_rows_per_class=max_rows_per_class)


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    labels = sorted({str(row.get("thermal_core_label") or "unknown") for row in rows})
    sides = sorted({str(row.get("side") or "unknown") for row in rows})
    untrusted = [row for row in rows if str(row.get("candidate_price_trust_status") or "") == "untrusted"]
    return {
        "rows": len(rows),
        "by_label": {label: sum(1 for row in rows if row.get("thermal_core_label") == label) for label in labels},
        "by_side": {side: sum(1 for row in rows if row.get("side") == side) for side in sides},
        "trusted_price_rows": sum(1 for row in rows if str(row.get("candidate_price_trust_status") or "") == "trusted"),
        "untrusted_price_rows": len(untrusted),
        "by_untrusted_price_reason": {
            reason: sum(1 for row in untrusted if row.get("candidate_price_untrusted_reason") == reason)
            for reason in sorted({str(row.get("candidate_price_untrusted_reason") or "unknown") for row in untrusted})
        },
        "by_untrusted_price_label": {
            label: sum(1 for row in untrusted if row.get("thermal_core_label") == label)
            for label in labels
        },
        "untrusted_price_icaos": sorted(
            {
                str(row.get("icao") or "").strip().upper()
                for row in untrusted
                if str(row.get("icao") or "").strip()
            }
        ),
        "live_eligible": sum(1 for row in rows if row.get("scanner_live_eligible")),
        "max_priority_score": max([float(row.get("priority_score") or 0.0) for row in rows], default=0.0),
    }


def build_payload(
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    source_thermal_json: Path = SOURCE_THERMAL_MOVEMENT_JSON,
    settlement_source_audit_json: Path = SETTLEMENT_SOURCE_AUDIT_JSON,
    max_rows_per_class: int = DEFAULT_MAX_ROWS_PER_CLASS,
    current: Optional[datetime] = None,
    max_feature_log_rows: int = DEFAULT_MAX_FEATURE_LOG_ROWS,
) -> Dict[str, Any]:
    current_dt = current or datetime.now(timezone.utc)
    rows = build_candidates(
        feature_rows=read_recent_jsonl(feature_log_jsonl, max_rows=max_feature_log_rows),
        day_state_json=day_state_json,
        current=current_dt,
        max_rows_per_class=max_rows_per_class,
    )
    source_payload = read_json(source_thermal_json, {})
    source_rows = source_payload.get("rows") if isinstance(source_payload.get("rows"), list) else []
    source_summary = source_payload.get("summary") if isinstance(source_payload.get("summary"), Mapping) else {}
    enforce_source_current_date = bool(source_payload.get("generated_at_utc") or source_summary.get("local_date"))
    merged: Dict[Tuple[str, str, float, str, str], Dict[str, Any]] = {}
    for row in [
        *rows,
        *source_opportunity_candidates(
            source_rows,
            current=current_dt,
            enforce_current_date=enforce_source_current_date,
        ),
    ]:
        key = candidate_identity(row)
        previous = merged.get(key)
        if previous is None or float(row.get("priority_score") or 0.0) > float(previous.get("priority_score") or 0.0):
            merged[key] = dict(row)
    settlement_rows = settlement_source_rows_by_key(settlement_source_audit_json)
    rows = [
        attach_settlement_source_context(row, settlement_rows)
        for row in sort_and_limit_candidates(list(merged.values()), max_rows_per_class=max_rows_per_class)
    ]
    return {
        "generated_at_utc": now_utc(),
        "mode": "thermal_core_candidate_generator",
        "schema_version": 1,
        "config": {
            "max_rows_per_class": max_rows_per_class,
            "max_feature_log_rows": max_feature_log_rows,
        },
        "source_paths": {
            "feature_log": str(feature_log_jsonl),
            "day_state": str(day_state_json),
            "source_thermal_movement_audit": str(source_thermal_json),
            "settlement_source_audit": str(settlement_source_audit_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_thermal_core_candidate_generator(
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    source_thermal_json: Path = SOURCE_THERMAL_MOVEMENT_JSON,
    settlement_source_audit_json: Path = SETTLEMENT_SOURCE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    max_rows_per_class: int = DEFAULT_MAX_ROWS_PER_CLASS,
    max_feature_log_rows: int = DEFAULT_MAX_FEATURE_LOG_ROWS,
) -> Dict[str, Any]:
    payload = build_payload(
        feature_log_jsonl=feature_log_jsonl,
        day_state_json=day_state_json,
        source_thermal_json=source_thermal_json,
        settlement_source_audit_json=settlement_source_audit_json,
        max_rows_per_class=max_rows_per_class,
        max_feature_log_rows=max_feature_log_rows,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_candidate_generator()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_candidate_generator "
        f"rows={summary.get('rows')} "
        f"labels={summary.get('by_label')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
