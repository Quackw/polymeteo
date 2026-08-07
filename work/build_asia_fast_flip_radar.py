#!/usr/bin/env python3
"""Detect causal upshift and downshift ladder regimes in shadow mode."""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict, deque
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
MAX_ENTRY = 0.05
MAX_WATCH_ENTRY = 0.10
MAX_DOWNSHIFT_ENTRY = 0.20
MIN_LEADER_BID = 0.75
MIN_FALSE_UPPER_BID = 0.25
MAX_BUCKET_GAP_C = 2.1
MODEL_SUPPORT_COUNT = 2
REENTRY_PRIOR_BID = 0.15
ROTATION_DROP = 0.15
LOOKBACK_SECONDS = 20 * 60
TP = 0.25
MAX_FACT_AGE_MINUTES = 30.0
MAX_WU_AGE_MINUTES = 10.0
MAX_WU_METAR_DELTA_C = 0.5
MIN_SOURCE_TRUST = 0.6
MIN_SOURCE_CONSISTENCY = 0.7
MIN_EXACT_PROBABILITY = 0.05
WEATHER_TAKER_FEE_RATE = 0.05
FALSE_LEADER_STRATEGY_ID = "false_leader_reentry_v1"
FINAL_BID = 0.75
TRAILING_DROP = 0.20
MIN_STRATEGY_CASES = 20
OPERATIONAL_TAIL_BYTES = 64 * 1024 * 1024


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def read_jsonl(paths: Iterable[Path], max_bytes: int | None = None) -> Iterable[dict[str, Any]]:
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8", errors="replace") as handle:
            if max_bytes and path.stat().st_size > max_bytes:
                handle.seek(path.stat().st_size - max_bytes)
                handle.readline()
            for line in handle:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    yield value


def numeric_bucket(row: dict[str, Any]) -> float | None:
    normalized = fnum(row.get("bucket_c_normalized"))
    if normalized is not None:
        label = str(row.get("bucket_label") or "")
        if label.startswith(("≤", "≥", "<", ">")):
            return None
        return normalized
    label = str(row.get("bucket_label") or "").strip()
    if label.startswith(("≤", "≥", "<", ">")):
        return None
    return fnum(label)


def fill_price(row: dict[str, Any]) -> float | None:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    return fnum(fill.get("avg_price")) if fill.get("fully_filled") else None


def compact_row(row: dict[str, Any]) -> dict[str, Any]:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    compact_features = {
        "captured_with_book": features.get("captured_with_book"),
        "exact_bucket_probability": features.get("exact_bucket_probability"),
    }
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        compact_features[name] = {key: item.get(key) for key in ("relation", "tmax_c", "adjusted_tmax_c", "cycle_utc", "generated_at_utc", "fusion_status") if key in item}
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    weather_keys = ("captured_with_book", "fresh", "date_aligned", "weather_snapshot_utc", "observation_utc", "observation_age_minutes", "current_temp_c", "observed_max_c", "day_state", "closeout_mode", "remaining_gain_c", "temperature_phase", "trading_bias", "phenomena", "source_quality_grade", "observation_trust_score", "source_consistency_score", "observation_preference", "verification_ready", "wu_present", "wu_age_minutes", "wu_metar_delta_c", "source_conflict_flags", "stale_flags")
    return {
        key: row.get(key) for key in ("local_date", "side", "fetch_status", "bucket_c_normalized", "bucket_label", "token_id", "captured_at_utc", "icao", "city", "best_bid", "best_ask", "event_url")
    } | {
        "bids_top": [(fnum(level.get("price")), fnum(level.get("size"))) for level in row.get("bids_top", []) if isinstance(level, dict)],
        "fill_1usd": {"fully_filled": fill.get("fully_filled"), "avg_price": fnum(fill.get("avg_price")), "shares": fnum(fill.get("shares"))},
        "model_features": compact_features,
        "weather_facts": {key: weather.get(key) for key in weather_keys} if weather else {},
    }


def model_support(row: dict[str, Any]) -> tuple[bool, dict[str, str]]:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    votes = {}
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        votes[name] = str(item.get("relation") or "missing")
    supports = sum(value == "supports" for value in votes.values())
    against = sum(value == "against" for value in votes.values())
    return supports >= MODEL_SUPPORT_COUNT and against == 0, votes


def models_allow_fact_entry(row: dict[str, Any]) -> bool:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    probability = fnum((features.get("exact_bucket_probability") or {}).get("probability"))
    votes = {}
    for name in ("ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        votes[name] = str(item.get("relation") or "missing")
    both_against = votes.get("ifs") == "against" and votes.get("aifs") == "against"
    return not (both_against and (probability is None or probability < MIN_EXACT_PROBABILITY))


def model_fact_blockers(row: dict[str, Any]) -> list[str]:
    return [] if models_allow_fact_entry(row) else ["models_against_and_exact_probability_too_low"]


def fact_context(day_state: dict[str, Any], station: str, date: str, at: str) -> dict[str, Any]:
    state = day_state.get(station) if isinstance(day_state.get(station), dict) else {}
    metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
    signal_time, observation_time = parse_time(at), parse_time(metar.get("obs_dt"))
    aligned = bool(
        state.get("date") == date
        and signal_time
        and observation_time
        and -300 <= (signal_time - observation_time).total_seconds() <= 45 * 60
    )
    phase = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), dict) else {}
    return {
        "available": aligned,
        "observation_utc": metar.get("obs_dt") if aligned else None,
        "current_temp_c": fnum(metar.get("temp_c")) if aligned else None,
        "observed_max_c": fnum(state.get("day_max")) if aligned else None,
        "day_state": phase.get("state") if aligned else None,
        "closeout_mode": bool(phase.get("closeout_mode")) if aligned else None,
        "remaining_gain_c": fnum(phase.get("remaining_gain")) if aligned else None,
        "temperature_phase": phase.get("temperature_phase") if aligned else None,
        "trading_bias": phase.get("trading_bias") if aligned else None,
        "phenomena": metar.get("phenomena") if aligned and isinstance(metar.get("phenomena"), list) else [],
        "source": "latest_day_state_fallback" if aligned else None,
    }


def fact_for_row(row: dict[str, Any], day_state: dict[str, Any], station: str, date: str, at: str) -> dict[str, Any]:
    embedded = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    if embedded.get("captured_with_book"):
        return {
            "available": bool(embedded.get("fresh") and embedded.get("date_aligned")),
            "observation_utc": embedded.get("observation_utc"),
            "current_temp_c": fnum(embedded.get("current_temp_c")),
            "observed_max_c": fnum(embedded.get("observed_max_c")),
            "day_state": embedded.get("day_state"),
            "closeout_mode": bool(embedded.get("closeout_mode")),
            "remaining_gain_c": fnum(embedded.get("remaining_gain_c")),
            "temperature_phase": embedded.get("temperature_phase"),
            "trading_bias": embedded.get("trading_bias"),
            "phenomena": embedded.get("phenomena") if isinstance(embedded.get("phenomena"), list) else [],
            "observation_age_minutes": fnum(embedded.get("observation_age_minutes")),
            "weather_snapshot_utc": embedded.get("weather_snapshot_utc"),
            "source": "captured_with_book",
            "source_quality_grade": embedded.get("source_quality_grade"),
            "observation_trust_score": fnum(embedded.get("observation_trust_score")),
            "source_consistency_score": fnum(embedded.get("source_consistency_score")),
            "observation_preference": embedded.get("observation_preference"),
            "verification_ready": bool(embedded.get("verification_ready")),
            "wu_present": bool(embedded.get("wu_present")),
            "wu_age_minutes": fnum(embedded.get("wu_age_minutes")),
            "wu_metar_delta_c": fnum(embedded.get("wu_metar_delta_c")),
            "source_conflict_flags": embedded.get("source_conflict_flags") if isinstance(embedded.get("source_conflict_flags"), list) else [],
            "stale_flags": embedded.get("stale_flags") if isinstance(embedded.get("stale_flags"), list) else [],
        }
    return fact_context(day_state, station, date, at)


def source_blockers(fact: dict[str, Any]) -> list[str]:
    age = fact.get("observation_age_minutes")
    wu_age = fact.get("wu_age_minutes")
    delta = fact.get("wu_metar_delta_c")
    blockers = []
    if fact.get("source") != "captured_with_book": blockers.append("weather_not_captured_with_book")
    if not fact.get("available"): blockers.append("weather_unavailable_or_date_mismatch")
    if age is None: blockers.append("observation_age_missing")
    elif not 0 <= age <= MAX_FACT_AGE_MINUTES: blockers.append("observation_older_than_30m")
    if fact.get("source_quality_grade") not in {"A", "B", "C"}: blockers.append("source_quality_below_c")
    if (fact.get("observation_trust_score") or 0) < MIN_SOURCE_TRUST: blockers.append("source_trust_too_low")
    if (fact.get("source_consistency_score") or 0) < MIN_SOURCE_CONSISTENCY: blockers.append("source_consistency_too_low")
    if not fact.get("verification_ready"): blockers.append("source_not_verification_ready")
    if not fact.get("wu_present"): blockers.append("wu_missing")
    if wu_age is None: blockers.append("wu_age_missing")
    elif not 0 <= wu_age <= MAX_WU_AGE_MINUTES: blockers.append("wu_older_than_10m")
    if delta is None: blockers.append("wu_metar_delta_missing")
    elif abs(delta) > MAX_WU_METAR_DELTA_C: blockers.append("wu_metar_mismatch_over_0_5c")
    if "stale_metar" in fact.get("stale_flags", []): blockers.append("stale_metar")
    return blockers


def source_aligned(fact: dict[str, Any]) -> bool:
    return not source_blockers(fact)


def upper_fact_blockers(row: dict[str, Any], fact: dict[str, Any], bucket_c: float) -> list[str]:
    blockers = source_blockers(fact) + model_fact_blockers(row)
    observed, current = fact.get("observed_max_c"), fact.get("current_temp_c")
    remaining, phase = fact.get("remaining_gain_c"), fact.get("temperature_phase")
    if observed is None: blockers.append("observed_max_missing")
    if current is None: blockers.append("current_temp_missing")
    if fact.get("closeout_mode"): blockers.append("closeout_mode")
    if remaining is None: blockers.append("remaining_gain_missing")
    elif remaining < 0.4: blockers.append("remaining_gain_below_0_4c")
    if not phase: blockers.append("temperature_phase_missing")
    elif phase == "past_peak": blockers.append("temperature_phase_past_peak")
    if observed is not None and current is not None and float(observed) - float(current) > 1.5: blockers.append("already_cooled_over_1_5c")
    if observed is not None and not -0.49 <= bucket_c - float(observed) <= 1.1: blockers.append("candidate_not_adjacent_to_observed_max")
    return sorted(set(blockers))


def downshift_fact_blockers(row: dict[str, Any], fact: dict[str, Any], bucket_c: float) -> list[str]:
    blockers = source_blockers(fact) + model_fact_blockers(row)
    observed, current = fact.get("observed_max_c"), fact.get("current_temp_c")
    remaining, phase = fact.get("remaining_gain_c"), fact.get("temperature_phase")
    if observed is None: blockers.append("observed_max_missing")
    elif abs(float(observed) - bucket_c) > 0.49: blockers.append("candidate_not_equal_observed_max")
    if current is None: blockers.append("current_temp_missing")
    elif observed is not None and float(current) > float(observed) + 0.2: blockers.append("current_temp_above_observed_max")
    if phase == "morning_build": blockers.append("downshift_forbidden_during_morning_build")
    elif phase != "past_peak": blockers.append("downshift_requires_past_peak")
    if remaining is None: blockers.append("remaining_gain_missing")
    elif remaining > 0.4: blockers.append("remaining_gain_above_0_4c")
    cooled = observed is not None and current is not None and float(observed) - float(current) >= 0.5
    locked = fact.get("day_state") in {"STALLING", "PEAK_LOCKED"}
    cancel_upper = fact.get("trading_bias") == "cancel_upper_tail"
    wet = any("RA" in str(code).upper() or "TS" in str(code).upper() for code in fact.get("phenomena", []))
    if not (cooled or locked or cancel_upper or wet): blockers.append("no_stall_or_cooling_confirmation")
    return sorted(set(blockers))


def fact_supports_upper(fact: dict[str, Any], bucket_c: float) -> bool:
    observed, current = fact.get("observed_max_c"), fact.get("current_temp_c")
    remaining = fact.get("remaining_gain_c")
    phase = fact.get("temperature_phase")
    if not source_aligned(fact) or observed is None or current is None or fact.get("closeout_mode"):
        return False
    if remaining is None or remaining < 0.4 or not phase or phase == "past_peak":
        return False
    # A stale daily maximum is not a pre-hit when the station has already cooled.
    if float(observed) - float(current) > 1.5:
        return False
    distance = bucket_c - float(observed)
    return -0.49 <= distance <= 1.1


def fact_supports_downshift(fact: dict[str, Any], bucket_c: float) -> bool:
    observed, current = fact.get("observed_max_c"), fact.get("current_temp_c")
    remaining = fact.get("remaining_gain_c")
    if not source_aligned(fact) or observed is None or current is None:
        return False
    if fact.get("temperature_phase") != "past_peak" or remaining is None or remaining > 0.4:
        return False
    if abs(float(observed) - bucket_c) > 0.49 or float(current) > float(observed) + 0.2:
        return False
    cooled = float(observed) - float(current) >= 0.5
    past_peak = fact.get("temperature_phase") == "past_peak"
    cancel_upper = fact.get("trading_bias") == "cancel_upper_tail"
    locked = fact.get("day_state") in {"STALLING", "PEAK_LOCKED"}
    wet = any("RA" in str(code).upper() or "TS" in str(code).upper() for code in fact.get("phenomena", []))
    low_remaining = remaining is not None and remaining <= 0.4
    weather_stop = wet and remaining is not None and remaining <= 0.8
    return bool((cooled and (past_peak or cancel_upper or locked or weather_stop)) or (past_peak and low_remaining) or (cancel_upper and low_remaining))


def recent_peak(points: list[tuple[str, float]], at: str) -> float | None:
    current = parse_time(at)
    if current is None:
        return None
    values = []
    for timestamp, value in points:
        observed = parse_time(timestamp)
        if observed and 0 <= (current - observed).total_seconds() <= LOOKBACK_SECONDS:
            values.append(value)
    return max(values) if values else None


def sell_to_bids(row: dict[str, Any], shares: float) -> dict[str, Any]:
    remaining, proceeds = shares, 0.0
    for level in row.get("bids_top") if isinstance(row.get("bids_top"), list) else []:
        if isinstance(level, dict):
            price, size = fnum(level.get("price")), fnum(level.get("size"))
        elif isinstance(level, (list, tuple)) and len(level) >= 2:
            price, size = fnum(level[0]), fnum(level[1])
        else:
            continue
        if price is None or size is None:
            continue
        used = min(remaining, size)
        proceeds += used * price
        remaining -= used
        if remaining <= 1e-9:
            break
    sold = shares - remaining
    return {
        "fully_filled": remaining <= 1e-9,
        "shares_sold": round(sold, 8),
        "avg_price": round(proceeds / sold, 8) if sold else None,
        "proceeds_usd": round(proceeds, 8),
    }


def taker_fee(shares: float, price: float) -> float:
    return shares * WEATHER_TAKER_FEE_RATE * price * (1.0 - price)


def executable_net_pnl(execution: dict[str, Any], shares: float, entry_price: float) -> float | None:
    if not execution.get("fully_filled") or execution.get("avg_price") is None:
        return None
    entry_fee = taker_fee(shares, entry_price)
    exit_fee = taker_fee(shares, float(execution["avg_price"]))
    return round(float(execution["proceeds_usd"]) - 1.0 - entry_fee - exit_fee, 6)


def initialize_false_leader_strategy(signal: dict[str, Any]) -> None:
    if (signal.get("shadow_permission") != "SHADOW_ENTRY"
            or "model_supported_reentry" not in str(signal.get("mode"))):
        return
    entry_price = fnum(signal.get("entry_fill_1usd"))
    shares = fnum(signal.get("entry_shares"))
    if entry_price is None or shares is None or not 0 < entry_price <= MAX_ENTRY:
        return
    entry_fee = taker_fee(shares, entry_price)
    signal["false_leader_strategy"] = {
        "schema_version": "false_leader_reentry_position_v1",
        "strategy_id": FALSE_LEADER_STRATEGY_ID,
        "status": "open",
        "entry_at_utc": signal.get("opened_at_utc"),
        "entry_price": entry_price,
        "initial_shares": shares,
        "remaining_shares": shares,
        "entry_notional_usd": 1.0,
        "entry_fee_usd": round(entry_fee, 8),
        "total_cost_usd": round(1.0 + entry_fee, 8),
        "net_exit_proceeds_usd": 0.0,
        "exit_fees_usd": 0.0,
        "peak_bid": fnum(signal.get("entry_bid")) or 0.0,
        "completed_stages": [],
        "executions": [],
        "marked_net_pnl_usd": None,
        "realized_net_pnl_usd": None,
        "policy": "sell 50% at 2x; 25% at 4x; remainder at bid>=0.75 or 20% trail after 4x",
    }


def update_false_leader_strategy(
    signal: dict[str, Any], row: dict[str, Any], at: str, force_reason: str | None = None,
) -> None:
    state = signal.get("false_leader_strategy")
    if not isinstance(state, dict) or state.get("status") != "open":
        return
    bid = fnum(row.get("best_bid"))
    entry = fnum(state.get("entry_price"))
    initial = fnum(state.get("initial_shares"))
    remaining = fnum(state.get("remaining_shares"))
    if bid is None or entry is None or initial is None or remaining is None or remaining <= 1e-9:
        return

    completed = set(str(item) for item in state.get("completed_stages", []))
    previous_peak = fnum(state.get("peak_bid")) or 0.0
    state["peak_bid"] = max(previous_peak, bid)
    due: list[tuple[str, float]] = []
    if "take_profit_2x" not in completed and bid >= entry * 2:
        due.append(("take_profit_2x", initial * 0.50))
    if "take_profit_4x" not in completed and bid >= entry * 4:
        due.append(("take_profit_4x", initial * 0.25))

    final_reason = force_reason
    if final_reason is None and bid >= FINAL_BID:
        final_reason = "final_bid_75c"
    if (final_reason is None and "take_profit_4x" in completed
            and previous_peak > 0 and bid <= previous_peak * (1.0 - TRAILING_DROP)):
        final_reason = "trailing_20pct_after_4x"
    if final_reason:
        due = [(name, amount) for name, amount in due]
        reserved = sum(amount for _, amount in due)
        due.append((final_reason, max(0.0, remaining - reserved)))

    requested = min(remaining, sum(amount for _, amount in due))
    if requested > 1e-9:
        execution = sell_to_bids(row, requested)
        if execution.get("fully_filled"):
            avg_price = float(execution["avg_price"])
            sold = float(execution["shares_sold"])
            fee = taker_fee(sold, avg_price)
            net = float(execution["proceeds_usd"]) - fee
            stage_names = [name for name, amount in due if amount > 1e-9]
            state["remaining_shares"] = round(max(0.0, remaining - sold), 8)
            state["net_exit_proceeds_usd"] = round(float(state.get("net_exit_proceeds_usd") or 0) + net, 8)
            state["exit_fees_usd"] = round(float(state.get("exit_fees_usd") or 0) + fee, 8)
            state["completed_stages"] = list(dict.fromkeys(list(state.get("completed_stages", [])) + stage_names))
            state["executions"].append({
                "at_utc": at,
                "stages": stage_names,
                "shares_sold": sold,
                "avg_price": avg_price,
                "gross_proceeds_usd": execution["proceeds_usd"],
                "fee_usd": round(fee, 8),
                "net_proceeds_usd": round(net, 8),
            })

    remaining = fnum(state.get("remaining_shares")) or 0.0
    mark = sell_to_bids(row, remaining) if remaining > 1e-9 else {"fully_filled": True, "proceeds_usd": 0.0, "avg_price": None}
    if mark.get("fully_filled"):
        mark_fee = taker_fee(remaining, float(mark["avg_price"])) if remaining > 1e-9 else 0.0
        liquidation = float(mark["proceeds_usd"]) - mark_fee
        marked = float(state.get("net_exit_proceeds_usd") or 0) + liquidation - float(state["total_cost_usd"])
        state["marked_net_pnl_usd"] = round(marked, 6)
        state["mark_at_utc"] = at
        state["mark_bid"] = bid
    if remaining <= 1e-9:
        state["status"] = "closed"
        state["closed_at_utc"] = at
        state["realized_net_pnl_usd"] = round(float(state.get("net_exit_proceeds_usd") or 0) - float(state["total_cost_usd"]), 6)


def build(
    rows: Iterable[dict[str, Any]],
    date: str,
    day_state: dict[str, Any] | None = None,
    return_blocked: bool = False,
    seed_signals: Iterable[dict[str, Any]] = (),
    seed_blocked: Iterable[dict[str, Any]] = (),
):
    source = []
    for row in rows:
        if (str(row.get("local_date")) == date
                and str(row.get("side")).upper() == "YES"
                and row.get("fetch_status") == "ok"
                and numeric_bucket(row) is not None
                and row.get("token_id")
                and row.get("captured_at_utc")):
            source.append(compact_row(row))
    source.sort(key=lambda row: (str(row.get("captured_at_utc"))[:16], str(row.get("icao")), numeric_bucket(row) or -999))

    latest: dict[tuple[str, str], dict[str, Any]] = {}
    price_history: dict[tuple[str, str], deque[tuple[str, float]]] = defaultdict(deque)
    prior_bid_peak: dict[tuple[str, str], float] = defaultdict(float)
    signals: dict[str, dict[str, Any]] = {
        str(row.get("signal_key")): row
        for row in seed_signals
        if str(row.get("date")) == date and row.get("signal_key")
    }
    blocked_cases: dict[str, dict[str, Any]] = {
        str(row.get("blocked_key")): row
        for row in seed_blocked
        if str(row.get("date")) == date and row.get("blocked_key")
    }
    active_signal: dict[str, str] = {
        str(row.get("station")): key
        for key, row in signals.items()
        if row.get("shadow_permission") == "SHADOW_ENTRY" and row.get("active")
    }
    day_state = day_state or {}

    def invalidate(key: str, at: str, reason: str, observed_max: float | None = None) -> None:
        signal = signals.get(key)
        if not signal or not signal.get("active"):
            return
        row = latest.get((str(signal.get("station")), str(signal.get("token_id"))))
        shares = fnum(signal.get("entry_shares"))
        executable = sell_to_bids(row, shares) if row and shares else {"fully_filled": False}
        if row:
            update_false_leader_strategy(signal, row, at, force_reason=f"invalidation:{reason}")
        signal["active"] = False
        signal["status"] = "invalidated"
        signal["invalidated_at_utc"] = at
        signal["invalidation_reason"] = reason
        signal["observed_max_at_invalidation"] = observed_max
        signal["invalidation_exit"] = executable
        signal["invalidation_pnl_usd"] = round(executable["proceeds_usd"] - 1.0, 6) if executable.get("fully_filled") else None
        if active_signal.get(str(signal.get("station"))) == key:
            active_signal.pop(str(signal.get("station")), None)

    def register(key: str, payload: dict[str, Any], at: str) -> None:
        permission = payload.get("shadow_permission")
        if permission == "SHADOW_ENTRY":
            previous = active_signal.get(str(payload.get("station")))
            if previous and previous != key:
                invalidate(previous, at, "superseded_by_new_regime")
            payload["active"] = True
            payload["status"] = "active"
            active_signal[str(payload.get("station"))] = key
        else:
            payload["active"] = False
            payload["status"] = "watch_only"
        initialize_false_leader_strategy(payload)
        signals[key] = payload
        blocked_key = "|".join((str(payload.get("station")), date, str(payload.get("direction")), str(payload.get("token_id"))))
        if permission == "SHADOW_ENTRY" and blocked_key in blocked_cases:
            blocked_cases[blocked_key]["later_admitted"] = True
            blocked_cases[blocked_key]["admitted_at_utc"] = at
            blocked_cases[blocked_key]["admitted_signal_key"] = key

    def record_blocked(direction: str, candidate: dict[str, Any], entry: float, blockers: list[str], at: str, context: dict[str, Any]) -> None:
        token = str(candidate.get("token_id"))
        key = "|".join((str(candidate.get("icao")), date, direction, token))
        fill = candidate.get("fill_1usd") if isinstance(candidate.get("fill_1usd"), dict) else {}
        case = blocked_cases.get(key)
        if case is None:
            case = {
                "schema_version": "blocked_candidate_v1",
                "blocked_key": key,
                "first_blocked_at_utc": at,
                "last_blocked_at_utc": at,
                "station": candidate.get("icao"),
                "city": candidate.get("city"),
                "date": date,
                "direction": direction,
                "candidate_bucket": candidate.get("bucket_label"),
                "candidate_bucket_c": numeric_bucket(candidate),
                "token_id": token,
                "event_url": candidate.get("event_url"),
                "hypothetical_entry_fill_1usd": entry,
                "hypothetical_entry_shares": fnum(fill.get("shares")),
                "minimum_seen_entry_fill_1usd": entry,
                "observations": 0,
                "blocked_reasons": [],
                "blocker_counts": {},
                "first_context": context,
                "model_features_at_first_block": candidate.get("model_features"),
                "weather_facts_at_first_block": candidate.get("weather_facts"),
                "later_admitted": False,
                "latest_bid": fnum(candidate.get("best_bid")),
                "max_bid": fnum(candidate.get("best_bid")),
                "latest_executable_pnl_usd": None,
                "max_executable_pnl_usd": None,
                "tp_25_hit": False,
                "safety": {"shadow_only": True, "paper_only": True, "real_order_sent": False},
            }
            blocked_cases[key] = case
        if case.get("last_observation_cycle") == at:
            return
        case["last_observation_cycle"] = at
        case["last_blocked_at_utc"] = at
        case["observations"] += 1
        case["minimum_seen_entry_fill_1usd"] = min(float(case["minimum_seen_entry_fill_1usd"]), entry)
        reasons = set(case.get("blocked_reasons", []))
        reasons.update(blockers)
        case["blocked_reasons"] = sorted(reasons)
        counts = case.get("blocker_counts", {})
        for reason in blockers:
            counts[reason] = int(counts.get(reason, 0)) + 1
        case["blocker_counts"] = counts

    group_key = lambda row: (str(row.get("captured_at_utc"))[:16], str(row.get("icao")))
    for (_, station), batch_iter in groupby(source, key=group_key):
        batch = list(batch_iter)
        at = max(str(row.get("captured_at_utc")) for row in batch)
        for row in batch:
            token = str(row["token_id"])
            bid = fnum(row.get("best_bid"))
            latest[(station, token)] = row
            if bid is not None:
                points = price_history[(station, token)]
                points.append((str(row["captured_at_utc"]), bid))
                current = parse_time(row["captured_at_utc"])
                while points and current and parse_time(points[0][0]) and (current - parse_time(points[0][0])).total_seconds() > LOOKBACK_SECONDS:
                    points.popleft()

        ladder = [row for (icao, _), row in latest.items() if icao == station]
        ladder.sort(key=lambda row: numeric_bucket(row) or -999)

        current_fact = None
        for row in batch:
            fact = fact_for_row(row, day_state, station, date, str(row.get("captured_at_utc")))
            if source_aligned(fact):
                current_fact = fact
                break
        active_key = active_signal.get(station)
        if active_key and current_fact and current_fact.get("observed_max_c") is not None:
            signal = signals[active_key]
            observed_max = float(current_fact["observed_max_c"])
            bucket = float(signal["candidate_bucket_c"])
            if signal.get("direction") == "DOWN" and abs(observed_max - bucket) > 0.49:
                invalidate(active_key, at, "observed_max_changed", observed_max)
            elif signal.get("direction") == "UP" and observed_max > bucket + 0.49:
                invalidate(active_key, at, "observed_max_skipped_candidate", observed_max)
            elif signal.get("direction") == "UP" and abs(observed_max - bucket) <= 0.49:
                signal["status"] = "fact_reached_candidate"
                signal["fact_reached_candidate_at_utc"] = at
        for candidate in ladder:
            candidate_c = numeric_bucket(candidate)
            entry = fill_price(candidate)
            if candidate_c is None or entry is None or entry > MAX_WATCH_ENTRY:
                continue
            lower = [row for row in ladder if (numeric_bucket(row) or -999) < candidate_c]
            if not lower:
                continue
            leader = max(lower, key=lambda row: fnum(row.get("best_bid")) or -1)
            leader_c, leader_bid = numeric_bucket(leader), fnum(leader.get("best_bid"))
            if leader_c is None or leader_bid is None or leader_bid < MIN_LEADER_BID or candidate_c - leader_c > MAX_BUCKET_GAP_C:
                continue

            token = str(candidate["token_id"])
            supported, votes = model_support(candidate)
            fact = fact_for_row(candidate, day_state, station, date, str(candidate.get("captured_at_utc")))
            fact_lane_blockers = upper_fact_blockers(candidate, fact, candidate_c)
            fact_supported = not fact_lane_blockers
            previous_candidate_peak = prior_bid_peak[(station, token)]
            leader_peak = recent_peak(price_history[(station, str(leader["token_id"]))], at)
            leader_drop = round((leader_peak or leader_bid) - leader_bid, 6)
            modes = []
            model_lane_blockers = []
            if entry > MAX_ENTRY: model_lane_blockers.append("entry_above_5c")
            if not supported: model_lane_blockers.append("model_reentry_consensus_missing")
            if previous_candidate_peak < REENTRY_PRIOR_BID: model_lane_blockers.append("prior_candidate_peak_below_15c")
            model_lane_allowed = not model_lane_blockers
            if model_lane_allowed:
                modes.append("model_supported_reentry")
            if entry <= MAX_ENTRY and fact_supported:
                modes.append("fact_supported_upper_pre_hit")
            if entry <= MAX_WATCH_ENTRY and leader_drop >= ROTATION_DROP:
                modes.append("confirmed_ladder_rotation")
            if not (model_lane_allowed or (entry <= MAX_ENTRY and fact_supported)):
                blockers = sorted(set([f"model_lane:{item}" for item in model_lane_blockers] + [f"fact_lane:{item}" for item in (["entry_above_5c"] if entry > MAX_ENTRY else []) + fact_lane_blockers]))
                record_blocked("UP", candidate, entry, blockers, at, {"leader_bucket": leader.get("bucket_label"), "leader_bid": leader_bid, "leader_recent_peak_bid": leader_peak, "leader_drop": leader_drop})
            if not modes:
                continue

            mode = "+".join(modes)
            permission = "SHADOW_ENTRY" if supported or fact_supported else "WATCH_ONLY"
            key = "|".join((station, date, "UP", str(candidate.get("bucket_label")), mode))
            if key in signals:
                continue
            fill = candidate.get("fill_1usd") if isinstance(candidate.get("fill_1usd"), dict) else {}
            payload = {
                "schema_version": "weather_ladder_regime_v2",
                "signal_key": key,
                "opened_at_utc": candidate.get("captured_at_utc"),
                "station": station,
                "city": candidate.get("city"),
                "date": date,
                "direction": "UP",
                "candidate_bucket": candidate.get("bucket_label"),
                "candidate_bucket_c": candidate_c,
                "leader_bucket": leader.get("bucket_label"),
                "leader_bid": leader_bid,
                "leader_recent_peak_bid": leader_peak,
                "leader_drop": leader_drop,
                "entry_fill_1usd": entry,
                "entry_shares": fnum(fill.get("shares")),
                "entry_bid": fnum(candidate.get("best_bid")),
                "prior_candidate_peak_bid": previous_candidate_peak,
                "mode": mode,
                "shadow_permission": permission,
                "model_supported": supported,
                "model_votes": votes,
                "fact_supported": fact_supported,
                "fact": fact,
                "model_features": candidate.get("model_features"),
                "token_id": token,
                "event_url": candidate.get("event_url"),
                "max_bid": fnum(candidate.get("best_bid")),
                "latest_bid": fnum(candidate.get("best_bid")),
                "max_executable_pnl_usd": None,
                "latest_executable_pnl_usd": None,
                "tp_25_hit": False,
                "safety": {"shadow_only": True, "paper_only": True, "telegram_sent": False, "real_order_sent": False},
            }
            register(key, payload, at)

        # Mirror regime: the observed maximum stalls while false upper buckets
        # remain expensive or start collapsing toward the exact lower bucket.
        for candidate in ladder:
            candidate_c = numeric_bucket(candidate)
            entry = fill_price(candidate)
            if candidate_c is None or entry is None or entry > MAX_DOWNSHIFT_ENTRY:
                continue
            uppers = [row for row in ladder if candidate_c < (numeric_bucket(row) or -999) <= candidate_c + MAX_BUCKET_GAP_C]
            if not uppers:
                continue
            ranked = []
            for upper in uppers:
                upper_bid = fnum(upper.get("best_bid")) or 0.0
                peak = recent_peak(price_history[(station, str(upper["token_id"]))], at) or upper_bid
                ranked.append((max(upper_bid, peak), upper, upper_bid, peak))
            _, false_upper, false_upper_bid, false_upper_peak = max(ranked, key=lambda item: item[0])
            if max(false_upper_bid, false_upper_peak) < MIN_FALSE_UPPER_BID:
                continue

            supported, votes = model_support(candidate)
            fact = fact_for_row(candidate, day_state, station, date, str(candidate.get("captured_at_utc")))
            fact_lane_blockers = downshift_fact_blockers(candidate, fact, candidate_c)
            fact_supported = not fact_lane_blockers
            upper_drop = round(false_upper_peak - false_upper_bid, 6)
            modes = []
            if fact_supported:
                modes.append("fact_supported_downshift_stall")
            if upper_drop >= ROTATION_DROP and (fact_supported or supported):
                modes.append("confirmed_downshift_rotation")
            if not fact_supported:
                record_blocked("DOWN", candidate, entry, [f"fact_lane:{item}" for item in fact_lane_blockers], at, {"false_upper_bucket": false_upper.get("bucket_label"), "false_upper_bid": false_upper_bid, "false_upper_recent_peak_bid": false_upper_peak, "false_upper_drop": upper_drop})
            if not modes:
                continue

            mode = "+".join(modes)
            permission = "SHADOW_ENTRY" if fact_supported else "WATCH_ONLY"
            key = "|".join((station, date, "DOWN", str(candidate.get("bucket_label")), mode))
            if key in signals:
                continue
            fill = candidate.get("fill_1usd") if isinstance(candidate.get("fill_1usd"), dict) else {}
            token = str(candidate["token_id"])
            payload = {
                "schema_version": "weather_ladder_regime_v2",
                "signal_key": key,
                "opened_at_utc": candidate.get("captured_at_utc"),
                "station": station,
                "city": candidate.get("city"),
                "date": date,
                "direction": "DOWN",
                "candidate_bucket": candidate.get("bucket_label"),
                "candidate_bucket_c": candidate_c,
                "false_upper_bucket": false_upper.get("bucket_label"),
                "false_upper_bid": false_upper_bid,
                "false_upper_recent_peak_bid": false_upper_peak,
                "false_upper_drop": upper_drop,
                "entry_fill_1usd": entry,
                "entry_shares": fnum(fill.get("shares")),
                "entry_bid": fnum(candidate.get("best_bid")),
                "mode": mode,
                "shadow_permission": permission,
                "model_supported": supported,
                "model_votes": votes,
                "fact_supported": fact_supported,
                "fact": fact,
                "model_features": candidate.get("model_features"),
                "token_id": token,
                "event_url": candidate.get("event_url"),
                "max_bid": fnum(candidate.get("best_bid")),
                "latest_bid": fnum(candidate.get("best_bid")),
                "max_executable_pnl_usd": None,
                "latest_executable_pnl_usd": None,
                "tp_25_hit": False,
                "safety": {"shadow_only": True, "paper_only": True, "telegram_sent": False, "real_order_sent": False},
            }
            register(key, payload, at)

        for row in batch:
            token = str(row["token_id"])
            bid = fnum(row.get("best_bid"))
            if bid is not None:
                prior_bid_peak[(station, token)] = max(prior_bid_peak[(station, token)], bid)

        for signal in signals.values():
            if signal["station"] != station or str(signal["opened_at_utc"]) > at:
                continue
            if signal.get("shadow_permission") == "SHADOW_ENTRY" and signal.get("status") == "invalidated":
                continue
            row = latest.get((station, str(signal["token_id"])))
            bid = fnum(row.get("best_bid")) if row else None
            if bid is None:
                continue
            signal["latest_bid"] = bid
            signal["max_bid"] = max(fnum(signal.get("max_bid")) or 0, bid)
            shares = fnum(signal.get("entry_shares"))
            entry_price = fnum(signal.get("entry_fill_1usd"))
            if shares and entry_price:
                executable = sell_to_bids(row, shares)
                if executable["fully_filled"]:
                    pnl = round(executable["proceeds_usd"] - 1.0, 6)
                    net_pnl = executable_net_pnl(executable, shares, entry_price)
                    signal["latest_executable_pnl_usd"] = pnl
                    signal["latest_executable_net_pnl_usd"] = net_pnl
                    previous = fnum(signal.get("max_executable_pnl_usd"))
                    signal["max_executable_pnl_usd"] = pnl if previous is None else max(previous, pnl)
                    previous_net = fnum(signal.get("max_executable_net_pnl_usd"))
                    signal["max_executable_net_pnl_usd"] = net_pnl if previous_net is None else max(previous_net, net_pnl)
                    if net_pnl is not None and net_pnl >= TP:
                        signal["tp_25_hit"] = True
            update_false_leader_strategy(signal, row, at)

        for case in blocked_cases.values():
            if case["station"] != station or str(case["first_blocked_at_utc"]) > at:
                continue
            row = latest.get((station, str(case["token_id"])))
            bid = fnum(row.get("best_bid")) if row else None
            if bid is None:
                continue
            case["latest_bid"] = bid
            case["max_bid"] = max(fnum(case.get("max_bid")) or 0, bid)
            shares = fnum(case.get("hypothetical_entry_shares"))
            entry_price = fnum(case.get("hypothetical_entry_fill_1usd"))
            if shares and entry_price:
                executable = sell_to_bids(row, shares)
                if executable["fully_filled"]:
                    pnl = round(executable["proceeds_usd"] - 1.0, 6)
                    net_pnl = executable_net_pnl(executable, shares, entry_price)
                    case["latest_executable_pnl_usd"] = pnl
                    case["latest_executable_net_pnl_usd"] = net_pnl
                    previous = fnum(case.get("max_executable_pnl_usd"))
                    case["max_executable_pnl_usd"] = pnl if previous is None else max(previous, pnl)
                    previous_net = fnum(case.get("max_executable_net_pnl_usd"))
                    case["max_executable_net_pnl_usd"] = net_pnl if previous_net is None else max(previous_net, net_pnl)
                    if net_pnl is not None and net_pnl >= TP:
                        case["tp_25_hit"] = True

    result = sorted(signals.values(), key=lambda row: str(row.get("opened_at_utc")))
    summary = {
        "schema_version": "weather_ladder_regime_summary_v2",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date,
        "signals": len(result),
        "shadow_entries": sum(row["shadow_permission"] == "SHADOW_ENTRY" for row in result),
        "watch_only": sum(row["shadow_permission"] == "WATCH_ONLY" for row in result),
        "tp_25_hits": sum(bool(row.get("tp_25_hit")) for row in result),
        "model_supported_reentries": sum("model_supported_reentry" in row["mode"] for row in result),
        "false_leader_strategy_cases": sum(isinstance(row.get("false_leader_strategy"), dict) for row in result),
        "fact_supported_pre_hits": sum("fact_supported_upper_pre_hit" in row["mode"] for row in result),
        "confirmed_rotations": sum("confirmed_ladder_rotation" in row["mode"] for row in result),
        "upshift_signals": sum(row.get("direction") == "UP" for row in result),
        "downshift_signals": sum(row.get("direction") == "DOWN" for row in result),
        "fact_supported_downshifts": sum("fact_supported_downshift_stall" in row["mode"] for row in result),
        "confirmed_downshift_rotations": sum("confirmed_downshift_rotation" in row["mode"] for row in result),
        "active_shadow_entries": sum(row.get("shadow_permission") == "SHADOW_ENTRY" and row.get("active") for row in result),
        "invalidated_shadow_entries": sum(row.get("status") == "invalidated" for row in result),
        "policy": "shadow/paper only; no Telegram; no live orders; executable $1 books",
    }
    blocked_result = sorted(blocked_cases.values(), key=lambda row: str(row.get("first_blocked_at_utc")))
    marked = [fnum(row.get("latest_executable_pnl_usd")) for row in blocked_result if fnum(row.get("latest_executable_pnl_usd")) is not None]
    causal_blocked = [row for row in blocked_result if bool((row.get("weather_facts_at_first_block") or {}).get("captured_with_book"))]
    causal_marked = [fnum(row.get("latest_executable_pnl_usd")) for row in causal_blocked if fnum(row.get("latest_executable_pnl_usd")) is not None]
    summary["blocked_candidates"] = len(blocked_result)
    summary["blocked_tp_25_hits"] = sum(bool(row.get("tp_25_hit")) for row in blocked_result)
    summary["blocked_later_admitted"] = sum(bool(row.get("later_admitted")) for row in blocked_result)
    summary["blocked_latest_marked_pnl_usd"] = round(sum(marked), 6)
    summary["causal_blocked_candidates"] = len(causal_blocked)
    summary["legacy_pre_weather_snapshot_candidates"] = len(blocked_result) - len(causal_blocked)
    summary["causal_blocked_tp_25_hits"] = sum(bool(row.get("tp_25_hit")) for row in causal_blocked)
    summary["causal_blocked_latest_marked_pnl_usd"] = round(sum(causal_marked), 6)
    summary["causal_filters_saved_current_losses"] = sum(value < 0 for value in causal_marked)
    summary["causal_possible_missed_tp_touches"] = sum(bool(row.get("tp_25_hit")) for row in causal_blocked)
    if return_blocked:
        return result, blocked_result, summary
    return result, summary


def write(out: Path, date: str, rows: list[dict[str, Any]], summary: dict[str, Any], blocked: list[dict[str, Any]] | None = None) -> None:
    base = out / f"asia_fast_flip_radar_{date}"
    payload = {"summary": summary, "rows": rows}
    atomic(base.with_suffix(".json"), payload)
    atomic(out / f"weather_ladder_regime_radar_{date}.json", payload)
    lines = [
        "# Weather Ladder Regime Radar",
        "",
        f"- date: `{date}`",
        f"- signals: `{summary['signals']}`",
        f"- shadow entries: `{summary['shadow_entries']}`",
        f"- watch only: `{summary['watch_only']}`",
        f"- TP +25% hits: `{summary['tp_25_hits']}`",
        f"- upshift signals: `{summary['upshift_signals']}`",
        f"- downshift signals: `{summary['downshift_signals']}`",
        "",
        "Shadow research only. This report cannot send Telegram messages or place orders.",
    ]
    base.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cohort = [row for row in rows if isinstance(row.get("false_leader_strategy"), dict)]
    marked = [fnum(row["false_leader_strategy"].get("marked_net_pnl_usd")) for row in cohort]
    marked = [value for value in marked if value is not None]
    realized = [fnum(row["false_leader_strategy"].get("realized_net_pnl_usd")) for row in cohort]
    realized = [value for value in realized if value is not None]
    ordered = sorted(marked, reverse=True)
    cohort_summary = {
        "schema_version": "false_leader_reentry_cohort_summary_v1",
        "generated_at_utc": summary["generated_at_utc"],
        "date": date,
        "strategy_id": FALSE_LEADER_STRATEGY_ID,
        "cases": len(cohort),
        "open_positions": sum(row["false_leader_strategy"].get("status") == "open" for row in cohort),
        "closed_positions": sum(row["false_leader_strategy"].get("status") == "closed" for row in cohort),
        "x2_reached": sum("take_profit_2x" in row["false_leader_strategy"].get("completed_stages", []) for row in cohort),
        "x4_reached": sum("take_profit_4x" in row["false_leader_strategy"].get("completed_stages", []) for row in cohort),
        "marked_net_pnl_usd": round(sum(marked), 6),
        "realized_net_pnl_usd": round(sum(realized), 6),
        "marked_net_pnl_without_best_case_usd": round(sum(ordered[1:]), 6) if ordered else 0.0,
        "minimum_cases_for_review": MIN_STRATEGY_CASES,
        "ready_for_live_review": len(cohort) >= MIN_STRATEGY_CASES,
        "fee_model": "weather taker fee: shares * 0.05 * price * (1-price), entry and exits",
        "policy": "separate shadow/paper cohort; no Telegram; no live orders",
    }
    atomic(out / f"false_leader_reentry_cohort_{date}.json", {"summary": cohort_summary, "rows": cohort})
    cohort_lines = [
        "# False Leader Re-entry Cohort", "", f"- date: `{date}`", f"- cases: `{len(cohort)}`",
        f"- x2 reached: `{cohort_summary['x2_reached']}`", f"- x4 reached: `{cohort_summary['x4_reached']}`",
        f"- marked net PnL after fees: `{cohort_summary['marked_net_pnl_usd']}`",
        f"- marked net PnL without best case: `{cohort_summary['marked_net_pnl_without_best_case_usd']}`",
        f"- live review ready: `{cohort_summary['ready_for_live_review']}` ({len(cohort)}/{MIN_STRATEGY_CASES})", "",
        "Shadow research only. No Telegram messages or real orders.",
    ]
    (out / f"false_leader_reentry_cohort_{date}.md").write_text("\n".join(cohort_lines) + "\n", encoding="utf-8")
    if blocked is not None:
        blocker_counts: dict[str, int] = defaultdict(int)
        causal = [row for row in blocked if bool((row.get("weather_facts_at_first_block") or {}).get("captured_with_book"))]
        legacy = [row for row in blocked if row not in causal]
        for row in causal:
            for reason in row.get("blocked_reasons", []):
                blocker_counts[str(reason)] += 1
        blocked_summary = {
            "schema_version": "blocked_candidate_summary_v1",
            "generated_at_utc": summary["generated_at_utc"],
            "date": date,
            "blocked_candidates": len(blocked),
            "causal_blocked_candidates": len(causal),
            "legacy_pre_weather_snapshot_candidates": len(legacy),
            "tp_25_hits": summary["blocked_tp_25_hits"],
            "causal_tp_25_hits": summary["causal_blocked_tp_25_hits"],
            "later_admitted": summary["blocked_later_admitted"],
            "latest_marked_pnl_usd": summary["blocked_latest_marked_pnl_usd"],
            "causal_latest_marked_pnl_usd": summary["causal_blocked_latest_marked_pnl_usd"],
            "causal_filters_saved_current_losses": summary["causal_filters_saved_current_losses"],
            "causal_possible_missed_tp_touches": summary["causal_possible_missed_tp_touches"],
            "top_blockers": sorted(blocker_counts.items(), key=lambda item: (-item[1], item[0]))[:20],
            "policy": "control group only; never sends Telegram or orders",
        }
        atomic(out / f"blocked_candidate_journal_{date}.json", {"summary": blocked_summary, "rows": blocked})
        blocked_lines = ["# Blocked Candidate Journal", "", f"- date: `{date}`", f"- causal blocked candidates: `{len(causal)}`", f"- legacy pre-weather-snapshot candidates: `{len(legacy)}`", f"- causal TP +25% touches: `{blocked_summary['causal_tp_25_hits']}`", f"- causal latest marked PnL on hypothetical $1 entries: `{blocked_summary['causal_latest_marked_pnl_usd']}`", f"- filters saved current losses: `{blocked_summary['causal_filters_saved_current_losses']}`", f"- possible missed TP touches: `{blocked_summary['causal_possible_missed_tp_touches']}`", "", "Control group only. Rejected candidates cannot send Telegram messages or place orders."]
        (out / f"blocked_candidate_journal_{date}.md").write_text("\n".join(blocked_lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--day-state", type=Path, default=OUT / "weather_day_state_full_shadow.json")
    args = parser.parse_args()
    books = args.outputs / "temperature_ladder_books" / f"books_{args.date}.jsonl"
    prior = read_json(args.outputs / f"weather_ladder_regime_radar_{args.date}.json")
    prior_blocked = read_json(args.outputs / f"blocked_candidate_journal_{args.date}.json")
    rows, blocked, summary = build(
        read_jsonl([books], OPERATIONAL_TAIL_BYTES),
        args.date,
        read_json(args.day_state),
        return_blocked=True,
        seed_signals=prior.get("rows") or [],
        seed_blocked=prior_blocked.get("rows") or [],
    )
    write(args.outputs, args.date, rows, summary, blocked)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
