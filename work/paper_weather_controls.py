#!/usr/bin/env python3
"""Pure paper controls learned from screenshot reviews."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.hko_source_roles import apply_hko_official_weather


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def degree_ceiling_scenario(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """Describe reached-current / closing-next pair from the same real ladder."""
    facts = (
        snapshot.get("weather_facts")
        if isinstance(snapshot.get("weather_facts"), dict)
        else {}
    )
    observed_max = number(facts.get("observed_max_market_unit"))
    ladder = sorted(
        (
            row
            for row in snapshot.get("ladder") or []
            if isinstance(row, dict) and number(row.get("bucket")) is not None
        ),
        key=lambda row: number(row.get("bucket")) or -9999.0,
    )
    if observed_max is None or len(ladder) < 2:
        return None
    reached_index = None
    for index, row in enumerate(ladder):
        if (number(row.get("bucket")) or 9999.0) <= observed_max:
            reached_index = index
    if reached_index is None or reached_index + 1 >= len(ladder):
        return None
    reached, next_row = ladder[reached_index], ladder[reached_index + 1]
    next_bid = number(next_row.get("best_bid"))
    derived_no_ask = None if next_bid is None else round(1.0 - next_bid, 8)
    fifth_signal = (
        (snapshot.get("management_signal") or {}).get("signal")
        if isinstance(snapshot.get("management_signal"), dict)
        else None
    )
    day_state = str(facts.get("day_state") or "").upper()
    ceiling_evidence = (
        day_state in {"PEAK_LOCKED", "COOLING"}
        or str(fifth_signal or "").upper()
        in {"COOLING_STARTED", "HEATING_LIMITED"}
    )
    return {
        "schema_version": "degree_ceiling_paper_scenario_v1",
        "status": "OBSERVATION_ONLY",
        "captured_at_utc": snapshot.get("captured_at_utc"),
        "station": snapshot.get("station"),
        "market_date": snapshot.get("market_date"),
        "observed_max_market_unit": observed_max,
        "current_reached_bucket": reached.get("bucket"),
        "current_yes_book": {
            key: deepcopy(reached.get(key))
            for key in ("best_bid", "best_ask", "bid_depth", "ask_depth", "bids", "asks")
        },
        "next_bucket": next_row.get("bucket"),
        "next_yes_book": {
            key: deepcopy(next_row.get(key))
            for key in ("best_bid", "best_ask", "bid_depth", "ask_depth", "bids", "asks")
        },
        "next_no_indicative_ask": derived_no_ask,
        "next_no_price_status": (
            "derived_from_next_yes_bid_not_confirmed_no_book"
            if derived_no_ask is not None
            else "missing"
        ),
        "weather_diagnostic": facts.get("day_state"),
        "fifth_layer_signal": fifth_signal,
        "ceiling_evidence": ceiling_evidence,
        "paper_only": True,
        "live_order_allowed": False,
        "count_as_profit": False,
        "official_settlement_required": True,
        "confirmed_entry_required": True,
    }


def replay_screenshot_controls() -> dict[str, Any]:
    hko_official = {
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-07-28",
        "current_temp_c": 27.8,
        "daily_max_c": 29.5,
        "market_bucket": 29,
        "observed_at_utc": "2026-07-28T09:00:00+00:00",
        "generated_at_utc": "2026-07-28T09:10:00+00:00",
        "aviation_context": {"station": "VHHH", "temp_c": 30.0},
    }
    hko_facts = apply_hko_official_weather(
        {"current_temp_c": 30.0, "observed_max_c": 30.0, "day_state": "COOLING"},
        station="HKO",
        market_date="2026-07-28",
        official_payload=hko_official,
        reference_utc="2026-07-28T09:10:00+00:00",
    )
    controls = {
        "Shenzhen": {
            "station": "ZGSZ",
            "market_date": "2026-07-28",
            "weather_facts": {"observed_max_market_unit": 30.0, "day_state": "COOLING"},
            "management_signal": {"signal": "COOLING_STARTED"},
            "ladder": [{"bucket": 30, "best_ask": 0.22, "best_bid": 0.20}, {"bucket": 31, "best_ask": 0.35, "best_bid": 0.32}],
            "expected": (30, 31, True),
        },
        "Busan": {
            "station": "RKPK",
            "market_date": "2026-07-28",
            "weather_facts": {"observed_max_market_unit": 35.0, "day_state": "PEAK_LOCKED"},
            "management_signal": {"signal": "HEATING_LIMITED"},
            "ladder": [{"bucket": 35, "best_ask": 0.28, "best_bid": 0.24}, {"bucket": 36, "best_ask": 0.42, "best_bid": 0.38}],
            "expected": (35, 36, True),
        },
        "Wellington": {
            "station": "NZWN",
            "market_date": "2026-07-28",
            "weather_facts": {"observed_max_market_unit": 13.0, "day_state": "BUILDING"},
            "management_signal": {"signal": "HEATING_CONTINUES"},
            "ladder": [{"bucket": 13, "best_ask": 0.91, "best_bid": 0.88}, {"bucket": 14, "best_ask": 0.07, "best_bid": 0.05}],
            "expected": (13, 14, False),
        },
        "Hong Kong": {
            "station": "HKO",
            "market_date": "2026-07-28",
            "weather_facts": {**hko_facts, "observed_max_market_unit": 29.5},
            "management_signal": {"signal": "COOLING_STARTED"},
            "ladder": [{"bucket": 29, "best_ask": 0.45, "best_bid": 0.42}, {"bucket": 30, "best_ask": 0.35, "best_bid": 0.30}],
            "expected": (29, 30, True),
        },
    }
    results = {}
    for name, snapshot in controls.items():
        expected = snapshot.pop("expected")
        scenario = degree_ceiling_scenario(snapshot)
        actual = (
            scenario.get("current_reached_bucket") if scenario else None,
            scenario.get("next_bucket") if scenario else None,
            scenario.get("ceiling_evidence") if scenario else None,
        )
        results[name] = {
            "passed": actual == expected,
            "expected": expected,
            "actual": actual,
            "scenario": scenario,
        }
    return {
        "schema_version": "screenshot_control_replay_v1",
        "passed": sum(bool(row["passed"]) for row in results.values()),
        "total": len(results),
        "cases": results,
        "paper_only": True,
        "historical_profit_claimed": False,
    }


if __name__ == "__main__":
    output = replay_screenshot_controls()
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if output["passed"] == output["total"] else 1)
