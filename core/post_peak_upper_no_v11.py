"""Causal, weather-first post-peak upper-NO paper observations.

The contract is deliberately shadow-only.  It preserves every ladder row,
selects the first bucket above the official running maximum from weather
evidence, and only then describes whether the matching NO book was executable.
Market price never chooses the degree.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from core.degree_transition_shadow_contract import taker_fee


SCHEMA_VERSION = "post_peak_upper_no_v11_observation_v1"
BASE_ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
ROLES = (*BASE_ROLES, "higher_step_1_no")
POST_PEAK_PHASES = {"AFTER_EXPECTED_WINDOW"}
POST_PEAK_WATCH_STATES = {"POST_WINDOW_REVIEW", "DAILY_REVIEW"}
COOLING_VERDICTS = {"COOLING_STARTED"}
REHEATING_MARKERS = {
    "active_precipitation_widens_peak_window",
    "cloud_clearing_can_extend_heating",
    "post_rain_reheating_possible",
    "fifth_layer_supports_continued_heating",
}


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _local_clock_minutes(value: Any) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.hour * 60 + parsed.minute


def _contract(row: dict[str, Any]) -> dict[str, Any]:
    weather = row.get("weather_facts") or {}
    contract = weather.get("market_source_contract_v10")
    return contract if isinstance(contract, dict) else {}


def _weather_facts(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("weather_facts")
    return value if isinstance(value, dict) else {}


def _bucket_state(row: dict[str, Any]) -> str:
    physical = _contract(row).get("physical_bucket_state") or {}
    return str(physical.get("state") or "source_missing")


def _market_identity(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in (
            "token_id",
            "condition_id",
            "market_slug",
            "event_slug",
            "event_url",
            "local_date",
            "icao",
        )
        if row.get(key) not in (None, "")
    }


def _book_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in (
            "token_id",
            "side",
            "best_bid",
            "best_ask",
            "bid_depth_usd",
            "ask_depth_usd",
            "bids_top",
            "asks_top",
            "spread",
            "book_hash",
            "book_timestamp",
            "captured_at_utc",
            "capture_generation_id",
            "fetch_status",
        )
    }


def _levels(value: Any, *, reverse: bool) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        price = _number(item.get("price"))
        size = _number(item.get("size"))
        if price is not None and size is not None and 0.0 < price < 1.0 and size > 0.0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda item: item["price"], reverse=reverse)


def _sell_to_bids(levels: Any, shares: float) -> dict[str, Any]:
    remaining = max(float(shares), 0.0)
    proceeds = sold = 0.0
    for level in _levels(levels, reverse=True):
        quantity = min(remaining, level["size"])
        sold += quantity
        proceeds += quantity * level["price"]
        remaining -= quantity
        if remaining <= 1e-12:
            break
    return {
        "fully_filled": remaining <= 1e-12,
        "shares_requested": round(shares, 8),
        "shares_filled": round(sold, 8),
        "proceeds_usd": round(proceeds, 8),
        "average_bid": round(proceeds / sold, 8) if sold else None,
    }


def book_execution_observation(
    row: dict[str, Any],
    *,
    stake_usd: float = 1.0,
    fee_rate: float = 0.0,
) -> dict[str, Any]:
    """Describe entry, immediate exit and settlement payoff without ranking."""

    fill = row.get("fill_1usd") or {}
    average_ask = _number(fill.get("avg_price"))
    if average_ask is None and stake_usd == 1.0:
        average_ask = _number(row.get("best_ask"))
    rejection = None
    if row.get("fetch_status") != "ok":
        rejection = "book_fetch_failed"
    elif not bool(fill.get("fully_filled")):
        rejection = "stake_not_fully_executable"
    elif average_ask is None or not 0.0 < average_ask < 1.0:
        rejection = "invalid_executable_ask"

    shares = stake_usd / average_ask if rejection is None and average_ask else None
    entry_fee = (
        taker_fee(shares, average_ask, fee_rate)
        if shares is not None and average_ask is not None
        else None
    )
    exit_fill = _sell_to_bids(row.get("bids_top"), shares or 0.0)
    average_bid = _number(exit_fill.get("average_bid"))
    exit_fee = (
        taker_fee(shares, average_bid, fee_rate)
        if shares is not None and average_bid is not None and exit_fill["fully_filled"]
        else None
    )
    immediate_pnl = (
        float(exit_fill["proceeds_usd"])
        - stake_usd
        - float(entry_fee or 0.0)
        - float(exit_fee or 0.0)
        if rejection is None and exit_fill["fully_filled"]
        else None
    )
    settlement_win_pnl = (
        shares - stake_usd - float(entry_fee or 0.0)
        if shares is not None
        else None
    )
    return {
        "schema_version": "post_peak_upper_no_v11_execution_v1",
        "decision_influence": False,
        "price_selects_degree": False,
        "stake_usd": stake_usd,
        "entry_execution_status": "executable" if rejection is None else "unavailable",
        "entry_rejection": rejection,
        "two_sided_book_status": (
            "executable" if rejection is None and exit_fill["fully_filled"] else "entry_only"
            if rejection is None else "unavailable"
        ),
        "best_bid": row.get("best_bid"),
        "best_ask": row.get("best_ask"),
        "average_executable_ask": average_ask,
        "bid_depth_usd": row.get("bid_depth_usd"),
        "ask_depth_usd": row.get("ask_depth_usd"),
        "spread": row.get("spread"),
        "shares": round(shares, 8) if shares is not None else None,
        "entry_fee_usd": entry_fee,
        "immediate_bid_exit": exit_fill,
        "exit_fee_usd": exit_fee,
        "immediate_exit_pnl_usd": round(immediate_pnl, 6) if immediate_pnl is not None else None,
        "settlement_win_pnl_after_entry_costs_usd": (
            round(settlement_win_pnl, 6) if settlement_win_pnl is not None else None
        ),
        "break_even_win_probability": (
            round((stake_usd + float(entry_fee or 0.0)) / shares, 6)
            if shares else None
        ),
        "continuous_sizing": False,
        "all_observations_retained": True,
    }


def timing_assessment(
    timing: dict[str, Any] | None,
    *,
    capture_at_utc: Any,
    station: str,
    market_date: str,
) -> dict[str, Any]:
    timing = timing if isinstance(timing, dict) else {}
    if not timing:
        return {
            "schema_version": "post_peak_upper_no_v11_timing_assessment_v1",
            "decision_influence": False,
            "status": "incomplete",
            "reasons": ["peak_timing_observation_missing"],
            "warnings": [],
            "phase": None,
            "watch_status": None,
            "fifth_layer_verdict": None,
            "minutes_to_peak": {},
            "expected_peak_local": {},
            "historical_peak_range_local": {},
            "weather_recorded_at_utc": None,
            "source_cutoff_utc": None,
            "as_of_utc": None,
            "source_snapshot": {},
        }
    capture_at = _time(capture_at_utc)
    as_of = _time(timing.get("as_of_utc"))
    cutoff = _time(timing.get("source_cutoff_utc"))
    reasons: list[str] = []
    warnings: list[str] = []
    if str(timing.get("station") or "").upper() != station.upper():
        reasons.append("peak_timing_station_mismatch")
    if str(timing.get("local_date") or "") != market_date:
        reasons.append("peak_timing_date_mismatch")
    if capture_at is None:
        reasons.append("capture_time_missing")
    if as_of is None:
        reasons.append("peak_timing_as_of_missing")
    elif capture_at is not None and as_of > capture_at:
        reasons.append("peak_timing_future_leakage")
    if cutoff is None:
        reasons.append("peak_timing_source_cutoff_missing")
    elif capture_at is not None and cutoff > capture_at:
        reasons.append("weather_source_future_leakage")
    if timing.get("timezone_status") != "known":
        reasons.append("station_timezone_unknown")
    if timing.get("fallback_used") is True:
        reasons.append("official_peak_profile_missing")
    if timing.get("weather_context_usable") is not True:
        reasons.append("weather_context_not_usable")
    if timing.get("phase") not in POST_PEAK_PHASES:
        reasons.append("not_after_expected_peak_window")
    if timing.get("watch_status") not in POST_PEAK_WATCH_STATES:
        reasons.append("post_peak_review_not_reached")
    verdict = str(timing.get("fifth_layer_verdict") or "")
    if verdict not in COOLING_VERDICTS:
        reasons.append("cooling_not_confirmed")
    uncertainty = {str(item) for item in timing.get("uncertainty_reasons") or []}
    reheating = sorted(uncertainty & REHEATING_MARKERS)
    if reheating:
        reasons.append("reheating_still_possible")
        warnings.extend(reheating)
    if timing.get("timing_anomalies"):
        warnings.append("timing_anomalies_observed")
    return {
        "schema_version": "post_peak_upper_no_v11_timing_assessment_v1",
        "decision_influence": False,
        "status": "confirmed" if not reasons else "incomplete",
        "reasons": sorted(set(reasons)),
        "warnings": sorted(set(warnings)),
        "phase": timing.get("phase"),
        "watch_status": timing.get("watch_status"),
        "fifth_layer_verdict": timing.get("fifth_layer_verdict"),
        "minutes_to_peak": timing.get("minutes_to_peak") or {},
        "expected_peak_local": timing.get("expected_peak_local") or {},
        "historical_peak_range_local": timing.get("historical_peak_range_local") or {},
        "weather_recorded_at_utc": timing.get("weather_recorded_at_utc"),
        "source_cutoff_utc": timing.get("source_cutoff_utc"),
        "as_of_utc": timing.get("as_of_utc"),
        "source_snapshot": timing,
    }


def _role_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    yes_rows = sorted(
        (
            row for row in rows
            if str(row.get("side") or "").upper() == "YES"
            and _number(row.get("bucket_c")) is not None
        ),
        key=lambda row: float(row["bucket_c"]),
    )
    current_yes = next((row for row in yes_rows if _bucket_state(row) == "inside_bucket"), None)
    current_bucket = _number(current_yes.get("bucket_c")) if current_yes else None
    higher = [
        row for row in yes_rows
        if current_bucket is not None and _number(row.get("bucket_c")) is not None
        and float(row["bucket_c"]) > current_bucket
    ][:2]

    def matching_no(bucket: float | None) -> dict[str, Any] | None:
        return next(
            (
                row for row in rows
                if str(row.get("side") or "").upper() == "NO"
                and _number(row.get("bucket_c")) == bucket
            ),
            None,
        )

    return {
        "current_yes": current_yes,
        "current_no": matching_no(current_bucket),
        "higher_step_1_yes": higher[0] if len(higher) > 0 else None,
        "higher_step_2_yes": higher[1] if len(higher) > 1 else None,
        "higher_step_1_no": matching_no(_number(higher[0].get("bucket_c"))) if higher else None,
    }


def build_v11_case_observation(
    rows: Iterable[dict[str, Any]],
    *,
    peak_timing: dict[str, Any] | None,
    stake_usd: float = 1.0,
    fee_rate: float = 0.0,
) -> dict[str, Any]:
    all_rows = list(rows)
    first = all_rows[0] if all_rows else {}
    station = str(first.get("icao") or "")
    market_date = str(first.get("local_date") or "")
    generations = sorted({str(row.get("capture_generation_id") or "") for row in all_rows})
    capture_at = max(
        (_time(row.get("captured_at_utc")) for row in all_rows),
        default=None,
        key=lambda value: value or datetime.min.replace(tzinfo=timezone.utc),
    )
    roles = _role_rows(all_rows)
    alternatives: dict[str, Any] = {}
    for role in ROLES:
        row = roles.get(role)
        if row is None:
            alternatives[role] = {
                "comparison_role": role,
                "availability_status": "missing_observation",
                "decision_influence": False,
            }
            continue
        alternatives[role] = {
            "comparison_role": role,
            "availability_status": "captured",
            "token_id": row.get("token_id"),
            "bucket": row.get("bucket_c"),
            "side": row.get("side"),
            "market_identity": _market_identity(row),
            "book_snapshot": _book_snapshot(row),
            "source_contract": _contract(row),
            "execution": book_execution_observation(
                row, stake_usd=stake_usd, fee_rate=fee_rate
            ),
            "decision_influence": False,
        }
    timing = timing_assessment(
        peak_timing,
        capture_at_utc=capture_at,
        station=station,
        market_date=market_date,
    )
    current_weather_row = roles.get("current_yes") or first
    source_contract = _contract(current_weather_row)
    weather_facts = _weather_facts(current_weather_row)
    source_reasons: list[str] = []
    if not source_contract:
        source_reasons.append("station_source_contract_missing")
    if source_contract.get("date_aligned") is not True:
        source_reasons.append("station_source_date_misaligned")
    source_status = str(source_contract.get("source_status") or "source_missing")
    if source_status in {
        "source_missing",
        "row_missing",
        "date_mismatch",
        "date_misaligned",
        "missing_or_date_mismatch",
        "fetch_failed",
    }:
        source_reasons.append("station_running_max_unavailable")
    if source_contract.get("market_running_daily_max_c") is None:
        source_reasons.append("station_running_max_missing")
    source_snapshot = _time(source_contract.get("source_snapshot_utc"))
    source_observed = _time(source_contract.get("source_observed_at_utc"))
    observation_utc = _time(weather_facts.get("observation_utc"))
    for value, reason in (
        (source_snapshot, "station_source_snapshot_future_leakage"),
        (source_observed, "station_source_observation_future_leakage"),
        (observation_utc, "weather_observation_future_leakage"),
    ):
        if value is not None and capture_at is not None and value > capture_at:
            source_reasons.append(reason)
    capture_minutes = _local_clock_minutes(
        weather_facts.get("capture_local_time") or weather_facts.get("local_time")
    )
    max_time_text = str(weather_facts.get("observed_max_time_local") or "").strip()
    if capture_minutes is not None and max_time_text:
        try:
            hour_text, minute_text = max_time_text.split(":", 1)
            max_minutes = int(hour_text) * 60 + int(minute_text[:2])
        except (TypeError, ValueError):
            max_minutes = None
        if max_minutes is not None:
            if max_minutes > capture_minutes:
                source_reasons.append("running_max_time_in_future")
    legacy_max = _number(weather_facts.get("observed_max_c"))
    contract_max = _number(source_contract.get("market_running_daily_max_c"))
    if legacy_max is not None and contract_max is not None and abs(legacy_max - contract_max) > 0.15:
        source_reasons.append("running_max_source_conflict")
    if str(source_contract.get("settlement_station") or "").upper() == "HKO":
        epoch = source_contract.get("hko_day_epoch")
        if not isinstance(epoch, dict) or epoch.get("source_day_epoch_confirmed") is not True:
            source_reasons.append("hko_source_day_epoch_unconfirmed")
        else:
            decision_max = _number(epoch.get("decision_running_daily_max_c"))
            contract_max = _number(source_contract.get("market_running_daily_max_c"))
            if decision_max is None:
                source_reasons.append("hko_decision_running_max_missing")
            elif contract_max is None or abs(decision_max - contract_max) > 1e-9:
                source_reasons.append("hko_decision_running_max_mismatch")
    upper_no = alternatives["higher_step_1_no"]
    execution = upper_no.get("execution") or {}
    reasons = [*timing["reasons"], *source_reasons]
    if upper_no.get("availability_status") != "captured":
        reasons.append("upper_no_book_missing")
    elif execution.get("entry_execution_status") != "executable":
        reasons.append("upper_no_entry_not_executable")
    elif execution.get("two_sided_book_status") != "executable":
        reasons.append("upper_no_exit_depth_not_observed")

    paper_ready = not reasons
    missing_roles = [
        role for role in ROLES
        if alternatives[role].get("availability_status") != "captured"
    ]
    selection = (
        {
            "comparison_role": "higher_step_1_no",
            "token_id": upper_no.get("token_id"),
            "bucket": upper_no.get("bucket"),
            "side": "NO",
            "selection_status": "weather_confirmed_book_executable",
            "selection_formula": "weather_first_post_peak_next_bucket_no",
            "price_selects_degree": False,
            "stake_usd": stake_usd,
            "settlement_win_pnl_after_entry_costs_usd": execution.get(
                "settlement_win_pnl_after_entry_costs_usd"
            ),
        }
        if paper_ready else None
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "decision_influence": False,
        "paper_only": True,
        "shadow_only": True,
        "city": first.get("city") or station,
        "icao": station,
        "market_date": market_date,
        "capture_generation_id": generations[0] if len(generations) == 1 else None,
        "atomic_generation_status": "complete" if len(generations) == 1 and generations[0] else "mixed_or_missing",
        "observations_preserved": len(all_rows),
        "required_roles": list(ROLES),
        "missing_roles": missing_roles,
        "alternatives": alternatives,
        "weather_degree_selection": {
            "comparison_role": "higher_step_1_no",
            "bucket": upper_no.get("bucket"),
            "side": "NO",
            "status": "selected_by_weather" if upper_no.get("bucket") is not None else "degree_unavailable",
            "price_selects_degree": False,
            "running_daily_max_c": source_contract.get("market_running_daily_max_c"),
            "bucket_rule": source_contract.get("bucket_rule"),
        },
        "timing_assessment": timing,
        "source_assessment": {
            "status": "complete" if not source_reasons else "incomplete",
            "reasons": sorted(set(source_reasons)),
            "station_contract": source_contract,
            "weather_time_identity": {
                "capture_local_time": weather_facts.get("capture_local_time") or weather_facts.get("local_time"),
                "observed_max_time_local": weather_facts.get("observed_max_time_local"),
                "observation_utc": weather_facts.get("observation_utc"),
                "source_observed_at_utc": source_contract.get("source_observed_at_utc"),
                "source_snapshot_utc": source_contract.get("source_snapshot_utc"),
            },
        },
        "paper_candidate_status": "ready" if paper_ready else "observation_only",
        "paper_candidate_reasons": sorted(set(reasons)),
        "single_monetary_paper_selection": selection,
        "selection_policy": {
            "name": "post_peak_upper_no_v11",
            "order": ["official_station_weather", "peak_and_reheating", "degree", "book_and_costs"],
            "market_probability_used": False,
            "hard_price_filter": False,
            "all_observations_retained": True,
            "one_monetary_position_per_station_date": True,
            "decision_influence": False,
        },
        "safety": {
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
