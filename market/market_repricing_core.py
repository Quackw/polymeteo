from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from trading.project_trading import contract_anchor_temperature, summarize_market_alignment


UTC = timezone.utc


def parse_utc(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def round_half_up(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(float(value) + 0.5))


def minutes_since_midnight(local_time: Optional[str]) -> Optional[int]:
    if not local_time or ":" not in str(local_time):
        return None
    raw = str(local_time).strip()
    try:
        hour, minute = raw.split(":", 1)
        return int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return None


def format_minutes(delta_minutes: Optional[float]) -> str:
    if delta_minutes is None:
        return ""
    sign = "-" if delta_minutes < 0 else "+"
    return f"{sign}{abs(delta_minutes):.0f}m"


def market_key_signature(odds: Optional[Dict]) -> Optional[str]:
    if not odds:
        return None
    return "|".join(sorted(str(key) for key in odds))


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def market_state_from_row(row: Dict) -> Dict[str, Optional[float]]:
    market = row.get("market") or {}
    forecast = row.get("forecast") or {}
    odds = market.get("odds") or {}
    alignment = summarize_market_alignment(
        odds,
        forecast.get("final_max"),
        forecast.get("outcome"),
    ) or {}
    favorite_label = alignment.get("favorite_label")
    favorite_anchor = contract_anchor_temperature(favorite_label) if favorite_label is not None else None
    return {
        "favorite_label": favorite_label,
        "favorite_prob": safe_float(alignment.get("favorite_prob")),
        "favorite_anchor": safe_float(favorite_anchor),
        "implied_temp": safe_float(alignment.get("implied_temp")),
        "predicted_contract": market.get("predicted_contract"),
        "predicted_contract_price": safe_float(market.get("predicted_contract_price")),
        "odds_updated_at": market.get("odds_updated_at"),
        "key_signature": market_key_signature(odds),
    }


def find_first_max_timestamp(rows: Sequence[Dict], settlement_proxy_temp: Optional[float]) -> Optional[datetime]:
    if settlement_proxy_temp is None:
        return None
    for row in rows:
        observed = row.get("observed") or {}
        if safe_float(observed.get("day_max")) == settlement_proxy_temp:
            return parse_utc(row.get("timestamp_utc"))
    return None


def find_first_persistent_alignment(
    rows: Sequence[Dict],
    predicate,
    min_snapshots: int = 2,
) -> Optional[datetime]:
    run_start: Optional[datetime] = None
    run_count = 0
    run_index = -1
    for index, row in enumerate(rows):
        if predicate(row):
            if run_start is None:
                run_start = parse_utc(row.get("timestamp_utc"))
                run_index = index
            run_count += 1
            remaining = len(rows) - index - 1
            if run_count >= min_snapshots or (run_count == 1 and remaining == 0):
                return run_start
        else:
            run_start = None
            run_count = 0
            run_index = -1
    if run_start is not None and run_count > 0 and run_index >= len(rows) - min_snapshots:
        return run_start
    return None


def classify_leadlag(
    signal_aligned_at: Optional[datetime],
    market_aligned_at: Optional[datetime],
    fact_obvious_at: Optional[datetime],
    signal_noise_score: int,
    market_noise_score: int,
    ambiguous_settlement: bool,
) -> str:
    if signal_noise_score >= 8 and market_noise_score >= 6:
        return "false positive signal"

    if signal_aligned_at and market_aligned_at:
        diff_min = (market_aligned_at - signal_aligned_at).total_seconds() / 60.0
        if diff_min >= 30:
            return "signal-led move"
        if diff_min <= -30:
            if fact_obvious_at and signal_aligned_at > fact_obvious_at:
                return "late signal"
            return "market-led move"
        return "no-trade" if ambiguous_settlement else "simultaneous move"

    if signal_aligned_at and fact_obvious_at and signal_aligned_at < fact_obvious_at:
        return "signal-led move"
    if market_aligned_at and fact_obvious_at and market_aligned_at < fact_obvious_at:
        return "market-led move"
    if signal_aligned_at and fact_obvious_at and signal_aligned_at >= fact_obvious_at:
        return "late signal"
    if market_aligned_at and signal_aligned_at and signal_aligned_at > market_aligned_at:
        return "late signal"
    return "no-trade"


def build_scenario_tags(
    first_signal_change_local_min: Optional[int],
    settlement_proxy_temp: Optional[float],
    open_forecast_max: Optional[float],
    boundary_shift: bool,
    max_market_jump_c: Optional[float],
    late_reset_gap_c: Optional[float],
) -> List[str]:
    tags: List[str] = []
    if (
        settlement_proxy_temp is not None
        and open_forecast_max is not None
        and settlement_proxy_temp <= open_forecast_max - 1.5
        and first_signal_change_local_min is not None
        and first_signal_change_local_min <= 9 * 60
    ):
        tags.append("morning cold")
    if (
        settlement_proxy_temp is not None
        and open_forecast_max is not None
        and settlement_proxy_temp >= open_forecast_max + 1.5
        and first_signal_change_local_min is not None
        and 9 * 60 <= first_signal_change_local_min <= 15 * 60
    ):
        tags.append("daytime warming")
    if boundary_shift:
        tags.append("boundary-day shift")
    if late_reset_gap_c is not None and late_reset_gap_c >= 1.0:
        tags.append("late-day correction")
    if max_market_jump_c is not None and max_market_jump_c >= 1.5:
        tags.append("large reset")
    return tags


@dataclass
class DayAnalysis:
    icao: str
    local_date: str
    settlement_proxy_temp: Optional[float]
    settlement_proxy_label: Optional[int]
    first_signal_aligned_at: Optional[datetime]
    first_market_aligned_at: Optional[datetime]
    fact_obvious_at: Optional[datetime]
    leadlag_verdict: str
    scenario_tags: Tuple[str, ...]
    open_forecast_max: Optional[float]
    open_market_implied_temp: Optional[float]
    open_market_favorite: Optional[str]
    close_forecast_max: Optional[float]
    close_market_implied_temp: Optional[float]
    close_market_favorite: Optional[str]
    first_forecast_change_at: Optional[datetime]
    first_market_move_at: Optional[datetime]
    first_obs_move_at: Optional[datetime]
    boundary_shift: bool
    late_reset_gap_c: Optional[float]
    max_market_jump_c: Optional[float]
    forecast_change_count: int
    market_move_count: int
    notes: Tuple[str, ...]
