#!/usr/bin/env python3
"""Generate shadow candidates from the thermal core.

This is the missing bridge between "the physics looks interesting" and
"the operator/learning system has a concrete bucket to review".  It never
places orders and does not touch live flags.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import TimeOracle  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from project_thermal_core import (  # noqa: E402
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


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.md"
SOURCE_THERMAL_MOVEMENT_JSON = BASE_DIR / "reports" / "analysis" / "source_thermal_movement_audit.json"
DEFAULT_MAX_ROWS_PER_CLASS = 16
DEFAULT_MAX_FEATURE_LOG_ROWS = 12000
PRE_PEAK_STALL_MIN_LOCAL_HOUR = 10.5
POST_PEAK_UPPER_NO_MIN_LOCAL_HOUR = 12.0
PRE_PEAK_STALL_MAX_WARM30_C_H = 0.8
PRE_PEAK_STALL_MAX_WARM60_C_H = 1.1
PRE_PEAK_STALL_MAX_REMAINING_GAIN_C = 1.2
PRE_PEAK_STALL_MIN_YES = 0.18
CONFIRMED_LAG_MIN_UPPER_NEIGHBOR_YES = 0.20
CONFIRMED_LAG_MIN_LOWER_NEIGHBOR_YES = 0.60
YES_LADDER_HOT_MAX_ENTRY_YES = 0.55
PRINTED_BUCKET_MARKET_LAG_MAX_ENTRY_YES = 0.35
SOURCE_BRIDGE_HARD_ISSUES = {
    "actual_bucket_not_scanned",
    "market_topology_unavailable",
    "missing_actual_bucket",
    "no_actual_bucket",
    "no_feature_rows",
    "source_conflict",
    "weak_source_grade",
}
PRE_PEAK_SOURCE_OPPORTUNITY_CLASSES = {
    "pre_peak_stall_upper_NO_candidate",
    "pre_peak_stall_upper_NO_watch",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_recent_jsonl(path: Path, *, max_rows: int = DEFAULT_MAX_FEATURE_LOG_ROWS) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines: Iterable[str]
    try:
        with path.open("r", encoding="utf-8") as handle:
            lines = deque(handle, maxlen=max_rows)
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def current_market_local_date(icao: str, *, current: Optional[datetime] = None) -> Optional[str]:
    current = current or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(icao, now_utc=current).date().isoformat()
    except Exception:
        return None


def row_time(row: Mapping[str, Any]) -> datetime:
    return parse_utc(row.get("timestamp_utc") or row.get("generated_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)


def yes_price(row: Mapping[str, Any]) -> Optional[float]:
    value = safe_float(row.get("market_prob"))
    if value is None:
        return None
    if value > 1.0:
        value /= 100.0
    if 0.0 < value < 1.0:
        return value
    return None


def bucket_label_values(row: Mapping[str, Any]) -> list[Any]:
    return [
        row.get("contract_label"),
        row.get("market_label"),
        row.get("outcome_label"),
        row.get("label"),
        row.get("question"),
        row.get("slug"),
    ]


def bucket_label_matches(label: Any, bucket: Any) -> bool:
    bucket_value = safe_float(bucket)
    if bucket_value is None:
        return False
    text = str(label or "").strip().lower()
    if not text:
        return False
    text = (
        text.replace("°f", "")
        .replace("°c", "")
        .replace("degrees", "")
        .replace("degree", "")
        .replace("fahrenheit", "")
        .replace("celsius", "")
        .replace(" ", "")
    )
    text = text.replace("orhigher", "+").replace("orabove", "+").replace("andhigher", "+")
    try:
        if text.startswith(("≥", ">=")):
            return bucket_value >= float(text.lstrip("≥>="))
        if text.endswith("+"):
            return bucket_value >= float(text.rstrip("+"))
        if text.startswith(("≤", "<=")):
            return bucket_value <= float(text.lstrip("≤<="))
        if "-" in text:
            low, high = text.split("-", 1)
            return float(low) <= bucket_value <= float(high)
        return round(float(text)) == round(bucket_value)
    except (TypeError, ValueError):
        return False


def align_bucket_to_market_rows(bucket: Optional[int], rows: Sequence[Mapping[str, Any]]) -> Optional[int]:
    if bucket is None:
        return None
    matches: list[tuple[int, Mapping[str, Any]]] = []
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        if strike is None:
            continue
        strike_bucket = int(round(strike))
        labels = [label for label in bucket_label_values(row) if label]
        if labels:
            if any(bucket_label_matches(label, bucket) for label in labels):
                matches.append((strike_bucket, row))
        elif strike_bucket == bucket:
            matches.append((strike_bucket, row))
    if not matches:
        return bucket
    exact = [strike for strike, _row in matches if strike == bucket]
    if exact:
        return exact[0]
    lower_or_equal = [strike for strike, _row in matches if strike <= bucket]
    if lower_or_equal:
        return max(lower_or_equal)
    return matches[0][0]


def display_bucket(bucket: Any, unit: str, rows: Sequence[Mapping[str, Any]] = ()) -> str:
    bucket_value = safe_float(bucket)
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        if strike is None or bucket_value is None or int(round(strike)) != int(round(bucket_value)):
            continue
        for label in bucket_label_values(row):
            text = str(label or "").strip()
            if text and bucket_label_matches(text, bucket_value):
                lower_text = text.lower()
                if any(token in lower_text for token in ("°", "f", "c", "-", "≥", ">=", "≤", "<=", "+", "higher", "above")):
                    return text
                return f"{text}{unit}"
    if bucket_value is None:
        return f"?{unit}"
    return f"{bucket_value:g}{unit}"


def market_edge_pp(row: Mapping[str, Any], side: str) -> Optional[float]:
    edge = safe_float(row.get("edge_pct"))
    if edge is None:
        our_prob = safe_float(row.get("our_prob"))
        market_prob = yes_price(row)
        if our_prob is not None and market_prob is not None:
            edge = (our_prob - market_prob) * 100.0
    if edge is None:
        return None
    if abs(edge) <= 1.0:
        edge *= 100.0
    if side == "NO" and edge > 0:
        edge = -edge
    return round(edge, 3)


def latest_market_rows(rows: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    by_strike: Dict[float, Mapping[str, Any]] = {}
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        price = yes_price(row)
        if strike is None or price is None:
            continue
        previous = by_strike.get(strike)
        if previous is None or row_time(row) >= row_time(previous):
            by_strike[strike] = row
    return list(by_strike.values())


def grouped_current_feature_rows(
    feature_rows: Sequence[Mapping[str, Any]],
    *,
    current: Optional[datetime] = None,
) -> Dict[Tuple[str, str], List[Mapping[str, Any]]]:
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    current_dt = current or datetime.now(timezone.utc)
    for row in feature_rows:
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("target_local_date") or "").strip()
        if not icao or not local_date:
            continue
        today = current_market_local_date(icao, current=current_dt)
        if today and local_date != today:
            continue
        grouped[(icao, local_date)].append(row)
    return grouped


def source_blocked(snapshot: Mapping[str, Any]) -> bool:
    klass = str(snapshot.get("thermal_core_class") or "")
    risk = str(snapshot.get("thermal_core_source_risk") or "")
    return (
        "source_conflict" in klass
        or "source_divergence" in risk
        or "actual_temp_stale_for_live" in klass
        or "city_passport_degraded" in klass
    )


def candidate_identity(row: Mapping[str, Any]) -> Tuple[str, str, float, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("local_date") or ""),
        float(row.get("bucket_c") or 0.0),
        str(row.get("side") or ""),
        str(row.get("strategy_code") or ""),
    )


def local_hour(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        return int(hour) + int(minute[:2]) / 60.0
    except (TypeError, ValueError):
        return None


def pre_peak_stall_setup(snapshot: Mapping[str, Any]) -> bool:
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    if "post_peak_stall" in thermal_class or "fast_warm" in thermal_class:
        return False
    latest_hour = local_hour(snapshot.get("thermal_core_last_local"))
    if latest_hour is not None and latest_hour < PRE_PEAK_STALL_MIN_LOCAL_HOUR:
        return False
    warm30 = safe_float(snapshot.get("thermal_core_warm_rate_30m_c_h"))
    warm60 = safe_float(snapshot.get("thermal_core_warm_rate_60m_c_h"))
    remaining_gain = safe_float(snapshot.get("thermal_core_expected_remaining_gain_c"))
    slow_recent = warm30 is not None and warm30 <= PRE_PEAK_STALL_MAX_WARM30_C_H
    slow_hour = warm60 is not None and warm60 <= PRE_PEAK_STALL_MAX_WARM60_C_H
    little_left = remaining_gain is not None and remaining_gain <= PRE_PEAK_STALL_MAX_REMAINING_GAIN_C
    return (slow_recent and slow_hour) or (slow_recent and little_left) or (slow_hour and little_left)


def post_peak_upper_no_setup(snapshot: Mapping[str, Any]) -> bool:
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    if "post_peak_stall" not in thermal_class:
        return False
    latest_hour = local_hour(snapshot.get("thermal_core_last_local"))
    if latest_hour is not None and latest_hour < POST_PEAK_UPPER_NO_MIN_LOCAL_HOUR:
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


def snapshot_from_source_opportunity(row: Mapping[str, Any]) -> Dict[str, Any]:
    peak_local = row.get("peak_local")
    peak_hour = local_hour(peak_local)
    age_values = [
        safe_float(row.get("metar_age_min")),
        safe_float(row.get("wu_age_min")),
    ]
    age_values = [value for value in age_values if value is not None]
    source_flags = row.get("source_flags") if isinstance(row.get("source_flags"), list) else []
    return {
        "thermal_core_available": True,
        "thermal_core_class": row.get("thermal_class"),
        "thermal_core_points": row.get("thermal_points"),
        "thermal_core_current_c": row.get("current_c"),
        "thermal_core_day_max_c": row.get("day_max_c"),
        "thermal_core_peak_local": peak_local,
        "thermal_core_peak_hour": round(peak_hour, 3) if peak_hour is not None else None,
        "thermal_core_post_peak_stall_h": row.get("stall_h"),
        "thermal_core_warm_rate_30m_c_h": row.get("warm30_c_h"),
        "thermal_core_warm_rate_60m_c_h": row.get("warm60_c_h"),
        "thermal_core_warm_rate_120m_c_h": row.get("warm120_c_h"),
        "thermal_core_expected_remaining_gain_c": row.get("expected_remaining_gain_c"),
        "thermal_core_latest_utc": row.get("generated_at_utc") or row.get("upper_yes_source_timestamp_utc"),
        "thermal_core_actual_temp_age_min": min(age_values) if age_values else None,
        "thermal_core_freshness_status": "fresh",
        "thermal_core_fresh_for_live": True,
        "thermal_core_city_passport_status": "normal",
        "thermal_core_source_risk": ";".join(str(item) for item in source_flags),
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

    market_rows = latest_market_rows(rows)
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
    return {
        "rows": len(rows),
        "by_label": {label: sum(1 for row in rows if row.get("thermal_core_label") == label) for label in labels},
        "by_side": {side: sum(1 for row in rows if row.get("side") == side) for side in sides},
        "live_eligible": sum(1 for row in rows if row.get("scanner_live_eligible")),
        "max_priority_score": max([float(row.get("priority_score") or 0.0) for row in rows], default=0.0),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Thermal Core Candidate Generator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-first**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- By label: `{payload.get('summary', {}).get('by_label')}`",
        "",
        "| Class | Side | City | Bucket | YES | NO | Score | Why |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_label')} | {row.get('side')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')}{row.get('market_unit') or ''} | {row.get('yes_probability')} | "
            f"{row.get('no_price')} | {row.get('priority_score')} | {row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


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
