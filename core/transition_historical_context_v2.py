"""Leakage-safe prior-day context sidecars for Transition Trading V2."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Iterable, Mapping

from core.transition_dataset_v2 import parse_time


def _has_reversal(row: Mapping[str, Any]) -> bool:
    feature = (row.get("feature_snapshot") or {}).get("recent_temperature_sequence") or {}
    sequence = feature.get("value") or []
    values = []
    for item in sequence:
        try:
            values.append(float(item["temp_native"]))
        except (KeyError, TypeError, ValueError):
            continue
    for peak_index in range(len(values) - 2):
        peak = values[peak_index]
        for low_index in range(peak_index + 1, len(values) - 1):
            if peak - values[low_index] < 1.0:
                continue
            if max(values[low_index + 1:]) >= peak:
                return True
    return False


def build_daily_profiles(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("status") == "LABELLED":
            grouped[(str(row.get("station")), str(row.get("market_date")))].append(row)
    profiles = []
    for (station, market_date), day_rows in sorted(grouped.items()):
        observed = sorted(
            (parse_time(row.get("observed_at_utc")) for row in day_rows),
            key=lambda value: value or datetime.min,
        )
        observed = [value for value in observed if value is not None]
        gaps = [
            (later - earlier).total_seconds() / 60.0
            for earlier, later in zip(observed, observed[1:])
        ]
        label_times = [parse_time(row.get("label_known_at_utc")) for row in day_rows]
        label_times = [value for value in label_times if value is not None]
        profiles.append({
            "station": station,
            "market_date": market_date,
            "known_at_utc": max(label_times).isoformat() if label_times else None,
            "transition_count": len(day_rows),
            "plateau_terminal_count": sum(row.get("target_next_reached") is False for row in day_rows),
            "reheat_after_120m": any(gap >= 120.0 for gap in gaps),
            "maximum_reached_gap_minutes": max(gaps) if gaps else None,
            "reversal_observed": any(_has_reversal(row) for row in day_rows),
        })
    return profiles


def context_for_row(row: Mapping[str, Any], profiles: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    station = str(row.get("station") or "")
    decision = parse_time(row.get("decision_at_utc"))
    market_date = str(row.get("market_date") or "")
    eligible = []
    for profile in profiles:
        known = parse_time(profile.get("known_at_utc"))
        if (
            decision is not None and known is not None and known < decision
            and profile.get("station") == station
            and str(profile.get("market_date") or "") < market_date
        ):
            eligible.append(profile)
    days = len(eligible)
    transitions = sum(int(profile.get("transition_count") or 0) for profile in eligible)
    plateaus = sum(int(profile.get("plateau_terminal_count") or 0) for profile in eligible)
    reheats = sum(bool(profile.get("reheat_after_120m")) for profile in eligible)
    reversals = sum(bool(profile.get("reversal_observed")) for profile in eligible)
    return {
        "schema_version": "transition_historical_context_v2_v1",
        "dataset_row_id": row.get("dataset_row_id"),
        "station": station,
        "market_date": market_date,
        "decision_at_utc": row.get("decision_at_utc"),
        "status": "PROVEN" if days else "NO_PRIOR_CAUSAL_DAYS",
        "prior_day_count": days,
        "known_before_decision_count": days,
        "historical_plateau_context": {
            "terminal_transition_count": plateaus,
            "transition_count": transitions,
            "rate": plateaus / transitions if transitions else None,
        },
        "historical_reheat_context": {
            "day_count": reheats,
            "prior_day_count": days,
            "rate": reheats / days if days else None,
            "definition": "later_reached_event_after_gap_at_least_120_minutes",
        },
        "historical_reversal_context": {
            "day_count": reversals,
            "prior_day_count": days,
            "rate": reversals / days if days else None,
            "definition": "drop_at_least_1_native_degree_then_recover_to_prior_high",
        },
        "history_market_dates": [profile.get("market_date") for profile in eligible],
        "latest_history_known_at_utc": max(
            (profile.get("known_at_utc") for profile in eligible), default=None,
        ),
        "frozen_feature_snapshot_mutated": False,
        "decision_influence": False,
    }
