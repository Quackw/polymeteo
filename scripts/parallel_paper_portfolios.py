#!/usr/bin/env python3
"""Compare four paper-only weather portfolios without touching live systems.

The report keeps every observed case visible.  ``allocated=false`` means that
the portfolio would assign zero paper dollars to that case; it never means the
signal disappeared from the research census.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    from core.degree_transition_shadow_contract import (
        Candidate,
        Position,
        Quote,
        exit_policy_pnl,
        taker_fee,
    )
except ModuleNotFoundError:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from core.degree_transition_shadow_contract import (
            Candidate,
            Position,
            Quote,
            exit_policy_pnl,
            taker_fee,
        )
    except ModuleNotFoundError:
        # The 68 collector keeps the same paper contract under ``work/``.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "work"))
        from degree_transition_shadow_contract import (
            Candidate,
            Position,
            Quote,
            exit_policy_pnl,
            taker_fee,
        )


SCHEMA = "parallel_paper_portfolios_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}
PNL_LANES = ("fast_tp25", "partial_25_75", "hold")


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def iter_jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        try:
            source = path.open(encoding="utf-8")
        except OSError:
            continue
        with source:
            for line in source:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def official_payouts(cache: dict[str, Any]) -> dict[str, float]:
    payouts: dict[str, float] = {}
    for market in cache.values() if isinstance(cache, dict) else []:
        if not isinstance(market, dict):
            continue
        if market.get("resolution_status") != "resolved":
            continue
        confirmed = bool(
            market.get("official_result_confirmed")
            or market.get("local_day_finished")
            or market.get("closed_time")
        )
        if not confirmed:
            continue
        token_rows = market.get("token_settlements") or {}
        if not isinstance(token_rows, dict):
            continue
        for token_id, raw in token_rows.items():
            value = number(raw)
            if value in {0.0, 1.0}:
                payouts[str(token_id)] = float(value)
    return payouts


def load_closed_cases(journal: Path) -> list[dict[str, Any]]:
    opened: dict[str, dict[str, Any]] = {}
    pair_opened: dict[str, dict[str, Any]] = {}
    closed: list[dict[str, Any]] = []
    for row in iter_jsonl([journal]):
        event = row.get("event")
        if event == "opened":
            position = row.get("position") or {}
            token = str(position.get("token_id") or "")
            if token:
                opened[token] = {"case_key": row.get("case_key"), **position}
        elif event == "pair_opened":
            position = row.get("position") or {}
            key = str(position.get("market_date") or "")
            city = str(position.get("city") or "")
            if key and city:
                pair_opened[f"{city}|{key}"] = {
                    "case_key": row.get("case_key"),
                    **position,
                }
        elif event == "closed":
            result = row.get("result") or {}
            if not (
                result.get("official_result_confirmed")
                and result.get("local_day_finished")
            ):
                continue
            token = str(result.get("token_id") or "")
            source = opened.get(token, {})
            station = str(source.get("case_key") or row.get("case_key") or "").split("|")[0]
            closed.append(
                {
                    "case_id": token,
                    "position_type": "single",
                    "station": station,
                    "open": source,
                    "result": result,
                }
            )
        elif event == "pair_closed":
            result = row.get("result") or {}
            if not (
                result.get("official_result_confirmed")
                and result.get("local_day_finished")
            ):
                continue
            lookup = f"{result.get('city')}|{result.get('market_date')}"
            source = pair_opened.get(lookup, {})
            station = str(source.get("case_key") or row.get("case_key") or "").split("|")[0]
            tokens = sorted(
                str(leg.get("token_id") or "")
                for leg in (result.get("legs") or {}).values()
                if isinstance(leg, dict)
            )
            closed.append(
                {
                    "case_id": "pair:" + "+".join(tokens),
                    "position_type": "pair",
                    "station": station,
                    "open": source,
                    "result": result,
                }
            )
    closed.sort(
        key=lambda case: (
            str(case["result"].get("opened_at_utc") or ""),
            case["case_id"],
        )
    )
    return closed


def pnl_dict(value: Any) -> dict[str, float]:
    source = value if isinstance(value, dict) else {}
    return {lane: float(number(source.get(lane)) or 0.0) for lane in PNL_LANES}


def baseline_rows(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for case in cases:
        result = case["result"]
        rows.append(
            {
                "case_id": case["case_id"],
                "city": result.get("city"),
                "market_date": result.get("market_date"),
                "station": case["station"],
                "position_type": case["position_type"],
                "side": result.get("side"),
                "bucket": result.get("bucket"),
                "unit": result.get("unit"),
                "allocated": True,
                "allocation_usd": float(number(result.get("stake_usd")) or 1.0),
                "reason": "actual_paper_entry",
                "pnl": pnl_dict(result.get("pnl")),
            }
        )
    return rows


def bucket_contains(position: dict[str, Any], value: float) -> bool:
    low = number(position.get("bucket_low"))
    high = number(position.get("bucket_high"))
    return (low is None or value >= low) and (high is None or value < high)


def market_value_from_c(value_c: float, unit: str) -> float:
    return value_c if str(unit).upper() == "C" else value_c * 9.0 / 5.0 + 32.0


def fifth_weather_index(path: Path) -> dict[tuple[str, str], list[dict[str, Any]]]:
    index: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in iter_jsonl([path]):
        key = (str(row.get("icao") or ""), str(row.get("local_date") or ""))
        if all(key):
            index[key].append(row)
    for rows in index.values():
        rows.sort(key=lambda row: str(row.get("recorded_at_utc") or ""))
    return index


def latest_before(
    rows: list[dict[str, Any]], cutoff: datetime
) -> tuple[dict[str, Any] | None, float | None]:
    chosen = None
    chosen_at = None
    for row in rows:
        at = parse_time(row.get("recorded_at_utc"))
        if at is None or at > cutoff:
            continue
        if chosen_at is None or at > chosen_at:
            chosen, chosen_at = row, at
    age = (cutoff - chosen_at).total_seconds() / 60.0 if chosen_at else None
    return chosen, age


def late_heating_continuation_diagnostic(
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Retain late +1/+2C evidence without changing paper allocation."""
    day_state = str(snapshot.get("day_state") or "").upper()
    phase = str(snapshot.get("temperature_phase") or "").lower()
    late_context = (
        day_state in {"STALLING", "PEAK_LOCKED"}
        or phase in {"past_peak", "closing_day"}
    )
    evidence: list[str] = []
    current = number(snapshot.get("current_temp_c"))
    observed_max = number(snapshot.get("observed_max_c"))
    trends = [
        number(snapshot.get(name))
        for name in ("trend_15m_c", "trend_30m_c", "trend_60m_c")
    ]
    positive_trend = max(
        (value for value in trends if value is not None),
        default=None,
    )
    maximum_still_rising = bool(snapshot.get("max_adjusted_from_current")) or (
        current is not None
        and observed_max is not None
        and current >= observed_max - 0.05
        and positive_trend is not None
        and positive_trend >= 0.2
    )
    if maximum_still_rising:
        evidence.append("observed_max_still_rising")

    clouds = str(snapshot.get("cloud_category") or "").upper()
    clear_or_few = clouds in {"CLR", "CAVOK", "FEW", "SCT"}
    if clear_or_few:
        evidence.append("clear_or_limited_cloud")

    minutes_left = number(snapshot.get("minutes_to_window_end"))
    daylight_window = minutes_left is not None and minutes_left >= 45
    if daylight_window:
        evidence.append("daylight_window_at_least_45m")

    wind = number(snapshot.get("wind_speed_kt"))
    mixing_wind = wind is not None and 5 <= wind <= 25
    if mixing_wind:
        evidence.append("mixing_wind_5_to_25kt")

    flags = {
        str(flag).lower()
        for flag in (snapshot.get("source_conflict_flags") or [])
    }
    forecast_above = "forecast_above_daymax_after_peak" in flags
    if forecast_above:
        evidence.append("forecast_above_daymax_after_peak")

    remaining_gain = number(snapshot.get("remaining_gain_c"))
    if remaining_gain is not None and remaining_gain >= 0.5:
        evidence.append("remaining_gain_at_least_0_5c")

    physical_path = bool(
        clear_or_few
        and remaining_gain is not None
        and remaining_gain >= 0.5
        and (daylight_window or mixing_wind)
    )
    detected = bool(
        late_context
        and (maximum_still_rising or forecast_above or physical_path)
    )
    return {
        "detected": detected,
        "status": (
            "possible_late_heating_continuation"
            if detected else "not_detected"
        ),
        "non_blocking": True,
        "day_state": day_state,
        "temperature_phase": phase,
        "potential_gain_band_c": [1.0, 2.0] if detected else None,
        "evidence": evidence,
    }


def fifth_management_updates(
    rows: list[dict[str, Any]],
    opened_at: datetime,
) -> list[dict[str, Any]]:
    """Expose cutoff-safe post-entry decisions to the independent hold lane."""
    updates: list[dict[str, Any]] = []
    for row in rows:
        recorded = parse_time(row.get("recorded_at_utc"))
        if recorded is None or recorded < opened_at:
            continue
        snapshot = row.get("weather_snapshot") or {}
        decision = row.get("decision") or {}
        verdict = str(decision.get("verdict") or "")
        advisory = str(decision.get("paper_management_advisory") or "")
        if not advisory:
            advisory = (
                "protect_hold_lane"
                if verdict == "HEATING_CONTINUES"
                else "no_hold_override"
            )
        updates.append({
            "decision_recorded_at_utc": row.get("recorded_at_utc"),
            "source_cutoff_utc": row.get("source_cutoff_utc")
            or snapshot.get("source_cutoff_utc"),
            "verdict": verdict,
            "recommended_gate": decision.get("recommended_gate"),
            "diagnostic_flags": list(
                decision.get("diagnostic_flags") or []
            ),
            "paper_management_advisory": advisory,
            "advisory_only": True,
            "close_permission": False,
            "weather_facts_used": {
                key: snapshot.get(key)
                for key in (
                    "current_temp_c",
                    "observed_max_c",
                    "remaining_gain_c",
                    "trend_15m_c",
                    "trend_30m_c",
                    "trend_60m_c",
                    "shortwave_wm2",
                    "shortwave_change_30m_wm2",
                    "cloud_category",
                    "precip_mm_h",
                    "phenomena",
                )
            },
        })
    return updates


def fifth_compatibility(
    position: dict[str, Any],
    weather: dict[str, Any] | None,
    record_age_minutes: float | None,
) -> tuple[bool, str, dict[str, Any]]:
    if weather is None:
        return False, "no_fifth_layer_before_entry", {}
    snapshot = weather.get("weather_snapshot") or {}
    decision = weather.get("decision") or {}
    verdict = str(decision.get("verdict") or "")
    gate = str(decision.get("recommended_gate") or "")
    hard_blocks = list(decision.get("hard_blocks") or [])
    decision_diagnostics = list(decision.get("diagnostic_flags") or [])
    source_age = number(snapshot.get("source_age_minutes"))
    conflict = bool(snapshot.get("source_conflict"))
    severity = str(snapshot.get("source_conflict_severity") or "")
    management_advisory = str(
        decision.get("paper_management_advisory") or ""
    )
    if not management_advisory:
        management_advisory = (
            "protect_hold_lane"
            if verdict == "HEATING_CONTINUES"
            else "no_hold_override"
        )
    diagnostics = {
        "recorded_at_utc": weather.get("recorded_at_utc"),
        "record_age_minutes": record_age_minutes,
        "source_age_minutes": source_age,
        "verdict": verdict,
        "recommended_gate": gate,
        "hard_blocks": hard_blocks,
        "source_conflict": conflict,
        "source_conflict_severity": severity,
        "decision_diagnostic_flags": decision_diagnostics,
        "paper_management": {
            "advisory_only": True,
            "advisory": management_advisory,
            "close_permission": False,
            "decision_recorded_at_utc": weather.get("recorded_at_utc"),
            "weather_facts_used": {
                key: snapshot.get(key)
                for key in (
                    "current_temp_c",
                    "observed_max_c",
                    "remaining_gain_c",
                    "trend_15m_c",
                    "trend_30m_c",
                    "trend_60m_c",
                    "shortwave_wm2",
                    "shortwave_change_30m_wm2",
                    "cloud_category",
                    "precip_mm_h",
                    "phenomena",
                )
            },
        },
        "late_heating_continuation": (
            late_heating_continuation_diagnostic(snapshot)
        ),
    }
    if record_age_minutes is None or record_age_minutes > 30.0:
        return False, "stale_fifth_layer_record", diagnostics
    if source_age is None or source_age > 20.0:
        return False, "stale_weather_source", diagnostics
    if severity == "critical" or conflict:
        return False, "critical_weather_conflict", diagnostics
    if verdict == "UNCERTAIN" or gate == "observe_only":
        return False, "fifth_layer_uncertain", diagnostics

    observed_c = number(snapshot.get("observed_max_c"))
    if observed_c is None:
        return False, "missing_observed_max", diagnostics
    observed = market_value_from_c(observed_c, str(position.get("unit") or "C"))
    side = str(position.get("side") or "").upper()
    contains_observed = bucket_contains(position, observed)
    bucket_low = number(position.get("bucket_low"))
    above_observed = bucket_low is not None and bucket_low > observed

    if verdict == "HEATING_CONTINUES":
        compatible = (side == "YES" and above_observed) or (
            side == "NO" and contains_observed
        )
    elif verdict in {"HEATING_LIMITED", "COOLING_STARTED"}:
        compatible = (side == "YES" and contains_observed) or (
            side == "NO" and above_observed
        )
    else:
        compatible = False
    if not compatible:
        return False, "direction_or_bucket_mismatch", diagnostics
    # Physical stopping factors can confirm limited heating/cooling.  They are
    # therefore not treated as a generic technical failure in those verdicts.
    if hard_blocks and verdict == "HEATING_CONTINUES":
        return False, "heating_continues_with_hard_block", diagnostics
    return True, "fifth_layer_compatible", diagnostics


def fifth_rows(
    cases: list[dict[str, Any]], weather_path: Path
) -> list[dict[str, Any]]:
    index = fifth_weather_index(weather_path)
    rows = []
    for case in cases:
        result = case["result"]
        baseline = pnl_dict(result.get("pnl"))
        if case["position_type"] == "pair":
            rows.append(
                {
                    "case_id": case["case_id"],
                    "city": result.get("city"),
                    "market_date": result.get("market_date"),
                    "station": case["station"],
                    "allocated": False,
                    "allocation_usd": 0.0,
                    "reason": "pair_needs_separate_fifth_layer_rule",
                    "observation_pnl": baseline,
                    "pnl": {lane: 0.0 for lane in PNL_LANES},
                }
            )
            continue
        opened_at = parse_time(result.get("opened_at_utc"))
        if opened_at is None:
            weather, age = None, None
        else:
            weather, age = latest_before(
                index.get((case["station"], str(result.get("market_date") or "")), []),
                opened_at,
            )
        allocated, reason, diagnostics = fifth_compatibility(result, weather, age)
        diagnostics["paper_management_updates"] = (
            fifth_management_updates(
                index.get(
                    (
                        case["station"],
                        str(result.get("market_date") or ""),
                    ),
                    [],
                ),
                opened_at,
            )
            if opened_at is not None else []
        )
        rows.append(
            {
                "case_id": case["case_id"],
                "city": result.get("city"),
                "market_date": result.get("market_date"),
                "station": case["station"],
                "side": result.get("side"),
                "bucket": result.get("bucket"),
                "unit": result.get("unit"),
                "allocated": allocated,
                "allocation_usd": (
                    float(number(result.get("stake_usd")) or 1.0) if allocated else 0.0
                ),
                "reason": reason,
                "fifth_layer": diagnostics,
                "observation_pnl": baseline,
                "pnl": baseline if allocated else {lane: 0.0 for lane in PNL_LANES},
            }
        )
    return rows


def corrected_bucket(position: dict[str, Any]) -> float | None:
    bucket = number(position.get("bucket"))
    if bucket is None:
        return None
    return bucket - (1.0 if str(position.get("unit")).upper() == "C" else 2.0)


def fill_price(row: dict[str, Any]) -> float | None:
    fill = row.get("fill_1usd") or {}
    price = number(fill.get("avg_price"))
    if (
        price is not None
        and 0.0 < price < 1.0
        and bool(fill.get("fully_filled"))
        and (number(fill.get("cost_usd")) or 0.0) >= 0.999
    ):
        return price
    ask = number(row.get("best_ask"))
    if ask is not None and 0.0 < ask < 1.0 and (number(row.get("ask_depth_usd")) or 0) >= 1.0:
        return ask
    return None


def scan_bias_books(
    cases: list[dict[str, Any]],
    book_paths: list[Path],
    *,
    max_entry_lag_seconds: float,
    fee_rate: float,
    payouts: dict[str, float],
) -> dict[str, dict[str, Any]]:
    wanted: dict[tuple[str, str, str, float], list[dict[str, Any]]] = defaultdict(list)
    results: dict[str, dict[str, Any]] = {}
    for case in cases:
        position = case["result"]
        if case["position_type"] != "single" or str(position.get("side")).upper() != "YES":
            continue
        target = corrected_bucket(position)
        opened_at = parse_time(position.get("opened_at_utc"))
        if target is None or opened_at is None:
            continue
        descriptor = {
            "case": case,
            "opened_at": opened_at,
            "closed_at": parse_time(position.get("closed_at_utc")),
            "target_bucket": target,
            "entry": None,
            "tp_price": None,
            "tp_at_utc": None,
        }
        results[case["case_id"]] = descriptor
        wanted[
            (
                case["station"],
                str(position.get("market_date") or ""),
                "YES",
                target,
            )
        ].append(descriptor)

    for row in iter_jsonl(book_paths):
        bucket = number(row.get("bucket_c"))
        if bucket is None:
            continue
        key = (
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("side") or "").upper(),
            bucket,
        )
        descriptors = wanted.get(key)
        if not descriptors:
            continue
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None:
            continue
        for descriptor in descriptors:
            if captured < descriptor["opened_at"]:
                continue
            if descriptor["closed_at"] is not None and captured > descriptor["closed_at"]:
                continue
            entry = descriptor["entry"]
            if entry is None:
                lag = (captured - descriptor["opened_at"]).total_seconds()
                if lag > max_entry_lag_seconds:
                    continue
                price = fill_price(row)
                token_id = str(row.get("token_id") or "")
                if price is None or not token_id:
                    continue
                descriptor["entry"] = {
                    "captured_at_utc": row.get("captured_at_utc"),
                    "lag_seconds": lag,
                    "price": price,
                    "token_id": token_id,
                    "ask_depth_usd": number(row.get("ask_depth_usd")),
                    "spread": number(row.get("spread")),
                }
                continue
            if descriptor["tp_price"] is not None:
                continue
            if str(row.get("token_id") or "") != entry["token_id"]:
                continue
            bid = number(row.get("best_bid"))
            if bid is None or bid < entry["price"] * 1.25:
                continue
            shares = 1.0 / entry["price"]
            proceeds = shares * bid
            if (number(row.get("bid_depth_usd")) or 0.0) < proceeds:
                continue
            descriptor["tp_price"] = bid
            descriptor["tp_at_utc"] = row.get("captured_at_utc")

    for descriptor in results.values():
        entry = descriptor.get("entry")
        if not entry:
            descriptor["reason"] = "no_executable_corrected_bucket_within_lag"
            continue
        payout = payouts.get(entry["token_id"])
        if payout is None:
            descriptor["reason"] = "corrected_token_not_officially_settled"
            continue
        case = descriptor["case"]
        source = case["result"]
        target = descriptor["target_bucket"]
        unit = str(source.get("unit") or "C")
        width = 1.0 if unit.upper() == "C" else 2.0
        candidate = Candidate(
            city=str(source.get("city") or ""),
            market_date=str(source.get("market_date") or ""),
            bucket=target,
            unit=unit,
            side="YES",
            quote=Quote(
                bid=None,
                ask=entry["price"],
                bid_depth_usd=0.0,
                ask_depth_usd=float(entry.get("ask_depth_usd") or 0.0),
            ),
            expected_probability=None,
            observed_max=None,
            physically_confirmed=False,
            bucket_low=target - width / 2.0,
            bucket_high=target + width / 2.0,
            token_id=entry["token_id"],
        )
        fee = taker_fee(1.0 / entry["price"], entry["price"], fee_rate)
        position = Position(candidate, 1.0, entry["price"], fee)
        descriptor["payout"] = payout
        descriptor["entry_fee_usd"] = fee
        descriptor["pnl"] = exit_policy_pnl(
            position,
            final_value_per_share=payout,
            tp_price=descriptor.get("tp_price"),
            fee_rate=fee_rate,
        )
        descriptor["reason"] = "corrected_bucket_executable_and_settled"
    return results


def bias_rows(
    cases: list[dict[str, Any]], scanned: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    for case in cases:
        result = case["result"]
        baseline = pnl_dict(result.get("pnl"))
        side = str(result.get("side") or "").upper()
        common = {
            "case_id": case["case_id"],
            "city": result.get("city"),
            "market_date": result.get("market_date"),
            "station": case["station"],
            "position_type": case["position_type"],
            "original_side": result.get("side"),
            "original_bucket": result.get("bucket"),
            "unit": result.get("unit"),
            "observation_pnl": baseline,
        }
        if case["position_type"] == "pair":
            rows.append(
                {
                    **common,
                    "allocated": True,
                    "allocation_usd": float(number(result.get("stake_usd")) or 1.0),
                    "reason": "pair_unchanged_by_single_bucket_correction",
                    "pnl": baseline,
                }
            )
        elif side == "NO":
            rows.append(
                {
                    **common,
                    "allocated": True,
                    "allocation_usd": float(number(result.get("stake_usd")) or 1.0),
                    "reason": "no_side_unchanged_in_bias_experiment",
                    "pnl": baseline,
                }
            )
        else:
            descriptor = scanned.get(case["case_id"], {})
            pnl = descriptor.get("pnl")
            allocated = isinstance(pnl, dict)
            entry = descriptor.get("entry") or {}
            rows.append(
                {
                    **common,
                    "corrected_bucket": descriptor.get("target_bucket"),
                    "corrected_token_id": entry.get("token_id"),
                    "corrected_entry_price": entry.get("price"),
                    "corrected_entry_at_utc": entry.get("captured_at_utc"),
                    "entry_lag_seconds": entry.get("lag_seconds"),
                    "tp_price": descriptor.get("tp_price"),
                    "tp_at_utc": descriptor.get("tp_at_utc"),
                    "official_payout": descriptor.get("payout"),
                    "allocated": allocated,
                    "allocation_usd": 1.0 if allocated else 0.0,
                    "reason": descriptor.get("reason") or "missing_corrected_case",
                    "pnl": pnl_dict(pnl) if allocated else {lane: 0.0 for lane in PNL_LANES},
                }
            )
    return rows


def flip_rows(state: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for index, position in enumerate(state.get("positions") or []):
        if not isinstance(position, dict):
            continue
        position_id = str(
            position.get("position_id")
            or position.get("id")
            or f"{position.get('city')}|{position.get('market_date')}|{index}"
        )
        hold = position.get("hold") or {}
        status = str(position.get("status") or hold.get("status") or "")
        officially_closed = status == "closed_official" or hold.get("status") == "closed_official"
        raw_pnl = number(hold.get("pnl_usd"))
        if raw_pnl is None and officially_closed:
            raw_pnl = number(position.get("realized_pnl_usd"))
        pnl = float(raw_pnl or 0.0) if officially_closed else 0.0
        rows.append(
            {
                "case_id": position_id,
                "city": position.get("city"),
                "market_date": position.get("market_date"),
                "station": position.get("station"),
                "allocated": True,
                "allocation_usd": float(number(position.get("stake_usd")) or 1.0),
                "status": status,
                "officially_closed": officially_closed,
                "reason": (
                    "official_flip_close" if officially_closed else "open_flip_position"
                ),
                "pnl": {
                    "fast_tp25": 0.0,
                    "partial_25_75": 0.0,
                    "hold": pnl,
                },
                "exit_lanes": position.get("exit_lanes"),
            }
        )
    return rows


def flip_exit_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for lane in ("quick", "profit_25", "profit_75"):
        values: list[float] = []
        for row in rows:
            source = (row.get("exit_lanes") or {}).get(lane) or {}
            if source.get("status") != "closed_simulated":
                continue
            value = number((source.get("exit") or {}).get("pnl_usd"))
            if value is not None:
                values.append(value)
        largest_winner = max((value for value in values if value > 0.0), default=0.0)
        result[lane] = {
            "simulated_closes": len(values),
            "wins": sum(value > 0.0 for value in values),
            "losses": sum(value < 0.0 for value in values),
            "pnl_after_costs": round(sum(values), 6),
            "pnl_without_largest_winner": round(
                sum(values) - largest_winner, 6
            ),
            "official_settlement_result": False,
        }
    return result


def summarize(rows: list[dict[str, Any]], *, closed_only: bool = False) -> dict[str, Any]:
    visible = rows
    if closed_only:
        visible = [row for row in rows if row.get("officially_closed")]
    allocated = [row for row in visible if row.get("allocated")]
    totals = {
        lane: round(sum(pnl_dict(row.get("pnl"))[lane] for row in allocated), 6)
        for lane in PNL_LANES
    }
    without_largest: dict[str, float] = {}
    for lane in PNL_LANES:
        values = [pnl_dict(row.get("pnl"))[lane] for row in allocated]
        largest_winner = max((value for value in values if value > 0.0), default=0.0)
        without_largest[lane] = round(
            sum(values) - largest_winner, 6
        )
    hold_values = [pnl_dict(row.get("pnl"))["hold"] for row in allocated]
    capital = sum(
        float(number(row.get("allocation_usd")) or 0.0) for row in allocated
    )
    reasons: dict[str, int] = defaultdict(int)
    for row in visible:
        reasons[str(row.get("reason") or "unknown")] += 1
    return {
        "observed_cases": len(visible),
        "allocated_cases": len(allocated),
        "zero_dollar_observations": len(visible) - len(allocated),
        "paper_capital_usd": round(capital, 6),
        "official_hold_outcomes": {
            "wins": sum(value > 0.0 for value in hold_values),
            "losses": sum(value < 0.0 for value in hold_values),
            "flat": sum(value == 0.0 for value in hold_values),
        },
        "hold_return_on_allocated_capital": (
            round(totals["hold"] / capital, 6) if capital else None
        ),
        "pnl_after_costs": totals,
        "pnl_without_largest_winner": without_largest,
        "reasons": dict(sorted(reasons.items())),
    }


def add_baseline_comparison(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    baseline: list[dict[str, Any]],
) -> None:
    baseline_by_id = {row["case_id"]: row for row in baseline}
    allocated_ids = {
        row["case_id"]
        for row in rows
        if row.get("allocated")
    }
    matched = [
        baseline_by_id[case_id]
        for case_id in sorted(allocated_ids)
        if case_id in baseline_by_id
    ]
    matched_pnl = {
        lane: round(
            sum(pnl_dict(row.get("pnl"))[lane] for row in matched),
            6,
        )
        for lane in PNL_LANES
    }
    summary["matched_baseline_cases"] = len(matched)
    summary["matched_baseline_pnl_after_costs"] = matched_pnl
    summary["pnl_change_vs_matched_baseline"] = {
        lane: round(summary["pnl_after_costs"][lane] - matched_pnl[lane], 6)
        for lane in PNL_LANES
    }


def build_report(
    *,
    journal: Path,
    settlement_cache: Path,
    fifth_journal: Path,
    flip_state: Path,
    book_paths: list[Path],
    fee_rate: float,
    max_entry_lag_seconds: float,
) -> dict[str, Any]:
    cases = load_closed_cases(journal)
    payouts = official_payouts(read_json(settlement_cache, {}))
    baseline = baseline_rows(cases)
    fifth = fifth_rows(cases, fifth_journal)
    scanned = scan_bias_books(
        cases,
        book_paths,
        max_entry_lag_seconds=max_entry_lag_seconds,
        fee_rate=fee_rate,
        payouts=payouts,
    )
    bias = bias_rows(cases, scanned)
    flips = flip_rows(read_json(flip_state, {}))
    flip_closed = [row for row in flips if row.get("officially_closed")]
    baseline_summary = summarize(baseline)
    bias_summary = summarize(bias)
    fifth_summary = summarize(fifth)
    flip_summary = summarize(flips, closed_only=True)
    add_baseline_comparison(bias_summary, bias, baseline)
    add_baseline_comparison(fifth_summary, fifth, baseline)
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "safety": SAFETY,
        "contract": {
            "one_paper_dollar_per_allocated_case": True,
            "zero_dollar_rows_remain_visible": True,
            "fee_rate": fee_rate,
            "corrected_yes_step": {"C": -1.0, "F": -2.0},
            "corrected_entry_rule": (
                "first fully executable real ask at or after original entry, "
                f"within {max_entry_lag_seconds:g} seconds"
            ),
            "official_outcomes_only": True,
            "future_weather_records_forbidden": True,
            "portfolios_are_alternatives_do_not_sum": True,
        },
        "source_counts": {
            "official_closed_positions": len(cases),
            "official_closed_tokens": sum(
                2 if case["position_type"] == "pair" else 1 for case in cases
            ),
            "book_files": len(book_paths),
            "flip_positions": len(flips),
            "flip_officially_closed": len(flip_closed),
        },
        "portfolios": {
            "baseline": {
                "description": "Фактические бумажные входы действующего контура.",
                "summary": baseline_summary,
                "cases": baseline,
            },
            "temperature_bias_corrected": {
                "description": (
                    "Для YES проверяется соседняя корзина ниже на 1°C/2°F; "
                    "NO и единственная парная позиция оставлены без изменения."
                ),
                "summary": bias_summary,
                "cases": bias,
            },
            "fifth_layer_confirmed": {
                "description": (
                    "Фактический вход получает $1 только при совместимом и "
                    "свежем погодном решении, но все остальные случаи видны как $0."
                ),
                "summary": fifth_summary,
                "cases": fifth,
            },
            "real_flips": {
                "description": (
                    "Только отдельные prospective-позиции подтверждённых "
                    "переворотов; окончательный PnL — лишь по официальным закрытиям."
                ),
                "summary": flip_summary,
                "simulated_exit_lanes": flip_exit_summary(flips),
                "open_positions": len(flips) - len(flip_closed),
                "cases": flips,
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--fifth-journal", type=Path, required=True)
    parser.add_argument("--flip-state", type=Path, required=True)
    parser.add_argument("--book", action="append", type=Path, default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    parser.add_argument("--max-entry-lag-seconds", type=float, default=300.0)
    args = parser.parse_args()
    report = build_report(
        journal=args.journal,
        settlement_cache=args.settlement_cache,
        fifth_journal=args.fifth_journal,
        flip_state=args.flip_state,
        book_paths=args.book,
        fee_rate=max(0.0, args.fee_rate),
        max_entry_lag_seconds=max(0.0, args.max_entry_lag_seconds),
    )
    atomic_json(args.output, report)
    print(
        json.dumps(
            {
                name: payload["summary"]
                for name, payload in report["portfolios"].items()
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
