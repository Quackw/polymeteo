#!/usr/bin/env python3
"""WeatherBuck 2: paper-only hotter edge of a market-defined corridor.

The existing WeatherBuck cohorts remain unchanged controls.  This cohort reads
the already captured Market-First cases and follows exactly one $1 leg:
the third-ranked leg, but only when it is hotter than the market's first-ranked
leg.  The primary policy is hold to official settlement.  Historical reference
statistics are reported separately and never mixed into the prospective result.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


OUT = Path("/opt/weather-hunt/new-chat/outputs")
SOURCE_FILENAME = "weatherbuck_market_first_state.json"
STATE_FILENAME = "weatherbuck_v2_state.json"
REPORT_FILENAME = "WEATHERBUCK_2.json"
JOURNAL_FILENAME = "weatherbuck_v2_journal.jsonl"
SCHEMA_VERSION = "weatherbuck_v2_state_v1"
PAPER_STAKE_USD = 1.0
AVIATION_FILENAME = "aviation_weather_enrichment/latest.json"
DAY_STATE_FILENAME = "weather_day_state_full_shadow.json"
WEATHER_TIMELINE_LIMIT = 192
EXIT_TARGETS = {
    "quick": 0.0,
    "profit_25": 0.25,
    "profit_75": 0.75,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def atomic_text(path: Path, payload: str) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(payload, encoding="utf-8")
    os.replace(incoming, path)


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


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def leg_center(leg: dict[str, Any]) -> float | None:
    low = fnum(leg.get("interval_low_c"))
    high = fnum(leg.get("interval_high_c"))
    if low is not None and high is not None:
        return (low + high) / 2.0
    if low is not None:
        return low
    if high is not None:
        return high
    return None


def ranked_leg(case: dict[str, Any], rank: int) -> dict[str, Any] | None:
    for leg in case.get("legs", []):
        if int(fnum(leg.get("rank")) or 0) == rank:
            return leg
    return None


def classify_case(case: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    first = ranked_leg(case, 1)
    third = ranked_leg(case, 3)
    if first is None:
        return None, "missing_rank_1"
    if third is None:
        return None, "missing_rank_3"
    first_center = leg_center(first)
    third_center = leg_center(third)
    if first_center is None or third_center is None:
        return None, "open_ended_or_unknown_temperature_band"
    if third_center <= first_center:
        return None, "rank_3_not_hotter_than_rank_1"
    return third, "selected_hotter_rank_3"


def entry_total_cost(leg: dict[str, Any]) -> float:
    return PAPER_STAKE_USD + float(fnum(leg.get("entry_taker_fee_usd")) or 0.0)


def hold_result(source_case: dict[str, Any], leg: dict[str, Any]) -> float | None:
    if source_case.get("settlement_status") != "SETTLED":
        return None
    settlements = source_case.get("settlement_token_prices")
    if not isinstance(settlements, dict):
        return None
    settlement = fnum(settlements.get(str(leg.get("token_id"))))
    shares = fnum(leg.get("shares"))
    if settlement is None or shares is None:
        return None
    return shares * settlement - entry_total_cost(leg)


def price_band(price: float | None) -> str:
    if price is None:
        return "unknown"
    if price < 0.10:
        return "below_10c"
    if price < 0.20:
        return "10_to_20c"
    if price < 0.30:
        return "20_to_30c"
    return "30c_or_higher"


def control_baskets(source_case: dict[str, Any], selected_token: str) -> list[dict[str, Any]]:
    controls: list[dict[str, Any]] = []
    for leg in sorted(source_case.get("legs", []), key=lambda item: int(fnum(item.get("rank")) or 0)):
        controls.append({
            "rank": int(fnum(leg.get("rank")) or 0),
            "bucket": leg.get("bucket"),
            "token_id": str(leg.get("token_id") or ""),
            "temperature_center_c": leg_center(leg),
            "entry_avg_ask": fnum(leg.get("entry_avg_ask")),
            "entry_bid": fnum(leg.get("entry_bid")),
            "entry_market_probability": fnum(leg.get("entry_market_probability")),
            "entry_model_probability": fnum(leg.get("entry_model_probability")),
            "entry_model_edge": fnum(leg.get("entry_model_edge")),
            "shares": fnum(leg.get("shares")),
            "entry_taker_fee_usd": fnum(leg.get("entry_taker_fee_usd")),
            "entry_total_cost_usd": entry_total_cost(leg),
            "selected_by_weatherbuck_2": str(leg.get("token_id") or "") == selected_token,
        })
    return controls


def weather_label(snapshot: dict[str, Any]) -> str:
    if not snapshot or snapshot.get("date_aligned") is not True:
        return "not_date_aligned"
    state = str(snapshot.get("day_state") or "").upper()
    remaining = fnum(snapshot.get("remaining_gain_c"))
    if state in {"ACCELERATING", "BUILDING"} and (remaining is None or remaining >= 0.5):
        return "heating_supported"
    if state in {"PEAK_LOCKED", "COOLING"}:
        return "heating_opposed"
    if remaining is not None and remaining >= 0.5:
        return "heating_possible"
    return "uncertain"


def current_weather_snapshot(
    aviation: dict[str, Any],
    day_state: dict[str, Any],
    station: str,
    market_date: str,
    *,
    captured_at_utc: str,
) -> dict[str, Any]:
    aviation_rows = aviation.get("rows") if isinstance(aviation.get("rows"), dict) else {}
    aviation_row = aviation_rows.get(station) if isinstance(aviation_rows.get(station), dict) else {}
    fields = aviation_row.get("fields") if isinstance(aviation_row.get("fields"), dict) else {}
    city_state = day_state.get(station) if isinstance(day_state.get(station), dict) else {}
    info = (
        city_state.get("last_day_state_info")
        if isinstance(city_state.get("last_day_state_info"), dict)
        else {}
    )
    qc = (
        city_state.get("last_source_qc_info")
        if isinstance(city_state.get("last_source_qc_info"), dict)
        else {}
    )
    last_metar = (
        city_state.get("last_good_metar")
        if isinstance(city_state.get("last_good_metar"), dict)
        else {}
    )
    date_aligned = str(city_state.get("date") or "") == market_date
    snapshot = {
        "captured_at_utc": captured_at_utc,
        "market_date": market_date,
        "station": station,
        "date_aligned": date_aligned,
        "day_state": info.get("state"),
        "temperature_phase": info.get("temperature_phase"),
        "hours_to_peak": fnum(info.get("hours_to_peak")),
        "remaining_gain_c": fnum(info.get("remaining_gain")),
        "current_temp_c": fnum(fields.get("current_temp_c"))
        if fields.get("current_temp_c") is not None
        else fnum(last_metar.get("temp_c")),
        "observed_max_c": fnum(city_state.get("day_max")),
        "cloud_cover_category": fields.get("cloud_cover_category")
        or last_metar.get("cloud_cover_category"),
        "cloud_cover_pct": fnum(fields.get("cloud_cover_pct")),
        "low_cloud_pct": fnum(fields.get("low_cloud_pct")),
        "shortwave_wm2": fnum(fields.get("shortwave_wm2")),
        "humidity_pct": fnum(fields.get("humidity_pct")),
        "dew_point_c": fnum(fields.get("dew_point_c")),
        "wind_speed_kt": fnum(fields.get("wind_speed_kt"))
        if fields.get("wind_speed_kt") is not None
        else fnum(last_metar.get("wind_kt")),
        "wind_gust_kt": fnum(fields.get("wind_gust_kt")),
        "precip_mm_h": fnum(fields.get("precip_mm_h")),
        "cape_jkg": fnum(fields.get("cape_jkg")),
        "t850_c": fnum(fields.get("t850_c")),
        "aviation_quality_grade": aviation_row.get("quality_grade"),
        "aviation_quality_reasons": copy.deepcopy(aviation_row.get("quality_reasons") or []),
        "source_quality_grade": qc.get("source_quality_grade"),
        "source_conflict_flags": copy.deepcopy(qc.get("source_conflict_flags") or []),
        "stale_flags": copy.deepcopy(qc.get("stale_flags") or []),
        "observation_age_minutes": fnum(fields.get("observation_age_minutes")),
        "physics_age_minutes": fnum(fields.get("physics_age_minutes")),
        "source_cutoff_utc": aviation_row.get("source_cutoff_utc"),
    }
    snapshot["heating_diagnostic"] = weather_label(snapshot)
    snapshot["non_blocking"] = True
    return snapshot


def weather_signature(snapshot: dict[str, Any]) -> tuple[Any, ...]:
    return (
        snapshot.get("date_aligned"),
        snapshot.get("day_state"),
        snapshot.get("current_temp_c"),
        snapshot.get("observed_max_c"),
        snapshot.get("remaining_gain_c"),
        snapshot.get("cloud_cover_category"),
        snapshot.get("shortwave_wm2"),
        snapshot.get("heating_diagnostic"),
        tuple(snapshot.get("source_conflict_flags") or []),
    )


def append_weather_snapshot(target: dict[str, Any], snapshot: dict[str, Any]) -> None:
    target["latest_weather_snapshot"] = copy.deepcopy(snapshot)
    timeline = target.setdefault("weather_timeline", [])
    if not timeline or weather_signature(timeline[-1]) != weather_signature(snapshot):
        timeline.append(copy.deepcopy(snapshot))
        if len(timeline) > WEATHER_TIMELINE_LIMIT:
            del timeline[:-WEATHER_TIMELINE_LIMIT]


def exit_lanes() -> dict[str, dict[str, Any]]:
    lanes = {
        name: {
            "name": name,
            "status": "OPEN",
            "target_return": target,
            "requires_real_executable_bid": True,
        }
        for name, target in EXIT_TARGETS.items()
    }
    lanes["hold"] = {
        "name": "hold",
        "status": "OFFICIAL_PENDING",
        "official_settlement_only": True,
    }
    return lanes


def prospective_case(
    source_key: str,
    source_case: dict[str, Any],
    leg: dict[str, Any],
    weather: dict[str, Any],
) -> dict[str, Any]:
    selected = copy.deepcopy(leg)
    selected["source_rank"] = 3
    selected["relation_to_market_leader"] = "hotter"
    selected["entry_price_band"] = price_band(fnum(selected.get("entry_avg_ask")))
    entry_weather = copy.deepcopy(selected.get("entry_weather_snapshot") or {})
    entry_weather["heating_diagnostic"] = weather_label(entry_weather)
    entry_weather["non_blocking"] = True
    target = {
        "schema_version": "weatherbuck_v2_case_v1",
        "case_key": source_key,
        "source_case_key": source_key,
        "source_schema_version": source_case.get("schema_version"),
        "city": source_case.get("city"),
        "station": source_case.get("station"),
        "date": source_case.get("date"),
        "opened_at_utc": source_case.get("opened_at_utc"),
        "event_url": source_case.get("event_url"),
        "market_corridor": source_case.get("market_corridor"),
        "market_corridor_meta": source_case.get("market_corridor_meta"),
        "model_center_c": source_case.get("model_center_c"),
        "model_spread_c": source_case.get("model_spread_c"),
        "paper_stake_usd": PAPER_STAKE_USD,
        "entry_total_cost_usd": entry_total_cost(selected),
        "entry_execution_passport": copy.deepcopy(
            selected.get("entry_execution_passport") or {}
        ),
        "entry_weather_snapshot": entry_weather,
        "entry_weather_diagnostic": entry_weather.get("heating_diagnostic"),
        "control_baskets": control_baskets(source_case, str(selected.get("token_id") or "")),
        "selected_leg": selected,
        "exit_lanes": exit_lanes(),
        "primary_exit_policy": "HOLD_TO_OFFICIAL_SETTLEMENT",
        "status": "OPEN",
        "paper_only": True,
        "live_order_allowed": False,
        "telegram_sent": False,
    }
    append_weather_snapshot(target, weather)
    return target


def close_lane(
    lane: dict[str, Any],
    execution: dict[str, Any],
    *,
    cost: float,
    reason: str,
) -> None:
    proceeds = fnum(execution.get("net_proceeds_usd"))
    if proceeds is None:
        return
    pnl = proceeds - cost
    lane.update({
        "status": "EXITED",
        "exit_reason": reason,
        "exit_at_utc": execution.get("captured_at_utc"),
        "exit_execution": copy.deepcopy(execution),
        "pnl_after_costs_usd": round(pnl, 8),
        "return_after_costs": round(pnl / cost, 8) if cost else None,
    })


def update_exit_lanes(target: dict[str, Any], source_leg: dict[str, Any]) -> None:
    lanes = target.get("exit_lanes") if isinstance(target.get("exit_lanes"), dict) else {}
    cost = float(target.get("entry_total_cost_usd") or 0.0)
    opened_at = parse_time(target.get("opened_at_utc"))
    latest = (
        source_leg.get("latest_exit_execution")
        if isinstance(source_leg.get("latest_exit_execution"), dict)
        else {}
    )
    peak = (
        source_leg.get("peak_exit_execution")
        if isinstance(source_leg.get("peak_exit_execution"), dict)
        else {}
    )

    quick = lanes.get("quick")
    latest_at = parse_time(latest.get("captured_at_utc"))
    if (
        isinstance(quick, dict)
        and quick.get("status") == "OPEN"
        and latest
        and latest_at is not None
        and (opened_at is None or latest_at > opened_at)
    ):
        close_lane(quick, latest, cost=cost, reason="first_later_executable_bid")

    for name in ("profit_25", "profit_75"):
        lane = lanes.get(name)
        if not isinstance(lane, dict) or lane.get("status") != "OPEN":
            continue
        target_return = float(lane.get("target_return") or 0.0)
        qualifying: list[dict[str, Any]] = []
        for execution in (peak, latest):
            proceeds = fnum(execution.get("net_proceeds_usd"))
            if proceeds is not None and cost and (proceeds - cost) / cost >= target_return:
                qualifying.append(execution)
        if qualifying:
            selected = min(
                qualifying,
                key=lambda execution: str(execution.get("captured_at_utc") or ""),
            )
            close_lane(
                lane,
                selected,
                cost=cost,
                reason=f"real_executable_return_reached_{int(target_return * 100)}pct",
            )


def update_case(
    target: dict[str, Any],
    source_case: dict[str, Any],
    weather: dict[str, Any],
) -> None:
    source_leg = ranked_leg(source_case, 3)
    if source_leg is None:
        target["source_sync_status"] = "rank_3_missing_after_open"
        return
    target["source_sync_status"] = "synced"
    target["source_leg_status"] = source_leg.get("status")
    target["source_dynamic_exit_reason"] = source_leg.get("exit_reason")
    target["latest_source_at_utc"] = source_case.get("latest_at_utc")
    target["settlement_status"] = source_case.get("settlement_status")
    target["settled_at_utc"] = source_case.get("settled_at_utc")
    target["settlement_evidence"] = source_case.get("settlement_evidence")
    target["settlement_truth_c"] = source_case.get("settlement_truth_c")
    target["settlement_token_prices"] = copy.deepcopy(
        source_case.get("settlement_token_prices") or {}
    )
    append_weather_snapshot(target, weather)
    update_exit_lanes(target, source_leg)

    result = hold_result(source_case, target["selected_leg"])
    if result is not None:
        target["status"] = "SETTLED"
        target["hold_settlement_pnl_usd"] = round(result, 8)
        target["latest_mark_pnl_usd"] = round(result, 8)
        target["latest_mark_reason"] = "official_settlement"
        lanes = target.get("exit_lanes") if isinstance(target.get("exit_lanes"), dict) else {}
        hold = lanes.get("hold")
        if isinstance(hold, dict):
            hold.update({
                "status": "SETTLED",
                "pnl_after_costs_usd": round(result, 8),
                "settled_at_utc": source_case.get("settled_at_utc"),
                "settlement_evidence": source_case.get("settlement_evidence"),
            })
        for name in ("quick", "profit_25", "profit_75"):
            lane = lanes.get(name)
            if isinstance(lane, dict) and lane.get("status") == "OPEN":
                lane.update({
                    "status": "SETTLED_FALLBACK",
                    "pnl_after_costs_usd": round(result, 8),
                    "exit_reason": "target_not_reached_fallback_to_official_settlement",
                    "settled_at_utc": source_case.get("settled_at_utc"),
                })
        return

    latest_net = fnum(source_leg.get("latest_net_proceeds_usd"))
    if source_leg.get("status") == "OPEN" and latest_net is not None:
        target["latest_mark_pnl_usd"] = round(latest_net - float(target["entry_total_cost_usd"]), 8)
        target["latest_mark_reason"] = "current_executable_bid_from_source_leg"
    else:
        target["latest_mark_pnl_usd"] = None
        target["latest_mark_reason"] = "source_dynamic_exit_ignored_by_hold_policy"


def pnl_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "cases": 0,
            "pnl_after_costs_usd": 0.0,
            "pnl_without_largest_winner_usd": 0.0,
            "wins": 0,
            "losses": 0,
        }
    largest = max(values)
    return {
        "cases": len(values),
        "pnl_after_costs_usd": round(sum(values), 6),
        "pnl_without_largest_winner_usd": round(sum(values) - largest, 6),
        "largest_winner_usd": round(largest, 6),
        "wins": sum(value > 0 for value in values),
        "losses": sum(value < 0 for value in values),
    }


def historical_reference(source_cases: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[float]] = defaultdict(list)
    by_date: dict[str, list[float]] = defaultdict(list)
    observations = Counter()
    for case in source_cases.values():
        leg, reason = classify_case(case)
        observations[reason] += 1
        if leg is None:
            continue
        result = hold_result(case, leg)
        if result is None:
            continue
        groups["hotter_rank_3_all"].append(result)
        groups[price_band(fnum(leg.get("entry_avg_ask")))].append(result)
        by_date[str(case.get("date") or "unknown")].append(result)

    return {
        "evidence_class": "historical_reference_only_not_prospective",
        "groups": {name: pnl_stats(values) for name, values in sorted(groups.items())},
        "by_date": {date: pnl_stats(values) for date, values in sorted(by_date.items())},
        "source_observations": dict(observations),
    }


def build(
    source: dict[str, Any],
    prior: dict[str, Any],
    *,
    aviation: dict[str, Any] | None = None,
    day_state: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    aviation = aviation or {}
    day_state = day_state or {}
    source_cases = source.get("cases") if isinstance(source.get("cases"), dict) else {}
    if prior.get("schema_version") == SCHEMA_VERSION:
        cases = prior.get("cases") if isinstance(prior.get("cases"), dict) else {}
        started_at = str(prior.get("research_started_at_utc"))
    else:
        cases = {}
        started_at = now.replace(microsecond=0).isoformat()
    cutoff = parse_time(started_at) or now
    opened: list[dict[str, Any]] = []
    observations = Counter()

    for source_key, source_case in source_cases.items():
        opened_at = parse_time(source_case.get("opened_at_utc"))
        weather = current_weather_snapshot(
            aviation,
            day_state,
            str(source_case.get("station") or ""),
            str(source_case.get("date") or ""),
            captured_at_utc=now.replace(microsecond=0).isoformat(),
        )
        if source_key not in cases:
            if opened_at is None or opened_at < cutoff:
                observations["before_prospective_start"] += 1
                continue
            leg, reason = classify_case(source_case)
            observations[reason] += 1
            if leg is None:
                continue
            cases[source_key] = prospective_case(source_key, source_case, leg, weather)
            opened.append(copy.deepcopy(cases[source_key]))
        update_case(cases[source_key], source_case, weather)

    state = {
        "schema_version": SCHEMA_VERSION,
        "research_started_at_utc": started_at,
        "updated_at_utc": now.replace(microsecond=0).isoformat(),
        "source_filename": SOURCE_FILENAME,
        "aviation_filename": AVIATION_FILENAME,
        "day_state_filename": DAY_STATE_FILENAME,
        "cases": cases,
    }
    return state, opened, observations


def lane_pnl(case: dict[str, Any], lane_name: str) -> float | None:
    lanes = case.get("exit_lanes") if isinstance(case.get("exit_lanes"), dict) else {}
    lane = lanes.get(lane_name) if isinstance(lanes.get(lane_name), dict) else {}
    return fnum(lane.get("pnl_after_costs_usd"))


def grouped_hold_results(closed: list[dict[str, Any]]) -> dict[str, Any]:
    by_price: dict[str, list[float]] = defaultdict(list)
    by_weather: dict[str, list[float]] = defaultdict(list)
    by_city: dict[str, list[float]] = defaultdict(list)
    for case in closed:
        pnl = lane_pnl(case, "hold")
        if pnl is None:
            continue
        selected = case.get("selected_leg") if isinstance(case.get("selected_leg"), dict) else {}
        by_price[price_band(fnum(selected.get("entry_avg_ask")))].append(pnl)
        by_weather[str(case.get("entry_weather_diagnostic") or "unknown")].append(pnl)
        by_city[str(case.get("city") or "unknown")].append(pnl)
    return {
        "by_entry_price": {key: pnl_stats(values) for key, values in sorted(by_price.items())},
        "by_entry_weather": {key: pnl_stats(values) for key, values in sorted(by_weather.items())},
        "by_city": {key: pnl_stats(values) for key, values in sorted(by_city.items())},
    }


def control_results(closed: list[dict[str, Any]]) -> dict[str, Any]:
    by_rank: dict[str, list[float]] = defaultdict(list)
    for case in closed:
        settlements = (
            case.get("settlement_token_prices")
            if isinstance(case.get("settlement_token_prices"), dict)
            else {}
        )
        for control in case.get("control_baskets", []):
            token = str(control.get("token_id") or "")
            settlement = fnum(settlements.get(token))
            shares = fnum(control.get("shares"))
            cost = fnum(control.get("entry_total_cost_usd"))
            if settlement is None or shares is None or cost is None:
                continue
            by_rank[f"rank_{int(fnum(control.get('rank')) or 0)}"].append(
                shares * settlement - cost
            )
    return {key: pnl_stats(values) for key, values in sorted(by_rank.items())}


def report(
    state: dict[str, Any],
    source: dict[str, Any],
    opened: list[dict[str, Any]],
    observations: Counter,
) -> dict[str, Any]:
    cases = list(state.get("cases", {}).values())
    closed = [case for case in cases if case.get("status") == "SETTLED"]
    open_cases = [case for case in cases if case.get("status") != "SETTLED"]
    closed_pnl = [float(case.get("hold_settlement_pnl_usd") or 0.0) for case in closed]
    open_marks = [
        float(case["latest_mark_pnl_usd"])
        for case in open_cases
        if fnum(case.get("latest_mark_pnl_usd")) is not None
    ]
    lane_results_official = {
        lane: pnl_stats(
            [
                value
                for case in closed
                if (value := lane_pnl(case, lane)) is not None
            ]
        )
        for lane in ("quick", "profit_25", "profit_75", "hold")
    }
    lane_results_realized = {
        lane: pnl_stats(
            [
                value
                for case in cases
                if (value := lane_pnl(case, lane)) is not None
            ]
        )
        for lane in ("quick", "profit_25", "profit_75", "hold")
    }
    execution_proven = sum(
        bool((case.get("entry_execution_passport") or {}).get("fully_filled"))
        for case in cases
    )
    return {
        "schema_version": "weatherbuck_v2_report_v1",
        "generated_at_utc": state["updated_at_utc"],
        "paper_only": True,
        "live_permission": False,
        "telegram_permission": False,
        "order_permission": False,
        "policy_ru": (
            "Одна бумажная позиция $1 на город: третья по рыночному рангу корзина, "
            "только если она горячее лидера; основной выход — официальный исход."
        ),
        "summary": {
            "prospective_cases": len(cases),
            "opened_this_run": len(opened),
            "officially_closed": len(closed),
            "open": len(open_cases),
            "wins": sum(value > 0 for value in closed_pnl),
            "losses": sum(value < 0 for value in closed_pnl),
            "pnl_after_costs_usd": round(sum(closed_pnl), 6),
            "pnl_without_largest_winner_usd": (
                round(sum(closed_pnl) - max(closed_pnl), 6) if closed_pnl else 0.0
            ),
            "open_executable_mark_pnl_usd": round(sum(open_marks), 6),
            "open_with_current_mark": len(open_marks),
            "entry_execution_proven": execution_proven,
            "entry_execution_missing": len(cases) - execution_proven,
            "observations_this_run": dict(observations),
        },
        "exit_comparison_officially_closed_cases": lane_results_official,
        "exit_lanes_realized_so_far": lane_results_realized,
        "hold_result_breakdown": grouped_hold_results(closed),
        "control_basket_comparison": control_results(closed),
        "historical_reference": historical_reference(
            source.get("cases") if isinstance(source.get("cases"), dict) else {}
        ),
        "cases": sorted(cases, key=lambda case: (str(case.get("date")), str(case.get("city")))),
    }


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / STATE_FILENAME, state)
    atomic_json(out / REPORT_FILENAME, payload)
    if opened:
        with (out / JOURNAL_FILENAME).open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    summary = payload["summary"]
    historical = payload["historical_reference"]["groups"].get("hotter_rank_3_all", {})
    exits = payload["exit_comparison_officially_closed_cases"]
    lines = [
        "# WeatherBuck 2: верхний край",
        "",
        "Отдельное бумажное исследование. Исходный WeatherBuck не изменён.",
        "",
        "## Новая независимая выборка",
        "",
        f"- случаев: `{summary['prospective_cases']}`",
        f"- официально закрыто: `{summary['officially_closed']}`",
        f"- побед / поражений: `{summary['wins']} / {summary['losses']}`",
        f"- результат после расходов: `${summary['pnl_after_costs_usd']}`",
        f"- без крупнейшего победителя: `${summary['pnl_without_largest_winner_usd']}`",
        f"- вход подтверждён стаканом: `{summary['entry_execution_proven']}`",
        "",
        "## Сравнение выходов на официально закрытых случаях",
        "",
        "| Выход | Случаи | Результат | Без крупнейшего победителя |",
        "|---|---:|---:|---:|",
        (
            f"| Быстрый | {exits['quick']['cases']} | "
            f"${exits['quick']['pnl_after_costs_usd']} | "
            f"${exits['quick']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| +25% | {exits['profit_25']['cases']} | "
            f"${exits['profit_25']['pnl_after_costs_usd']} | "
            f"${exits['profit_25']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| +75% | {exits['profit_75']['cases']} | "
            f"${exits['profit_75']['pnl_after_costs_usd']} | "
            f"${exits['profit_75']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| Удержание | {exits['hold']['cases']} | "
            f"${exits['hold']['pnl_after_costs_usd']} | "
            f"${exits['hold']['pnl_without_largest_winner_usd']} |"
        ),
        "",
        "## Историческая справка — не смешивается с новой выборкой",
        "",
        f"- случаев: `{historical.get('cases', 0)}`",
        f"- результат после расходов: `${historical.get('pnl_after_costs_usd', 0)}`",
        f"- без крупнейшего победителя: `${historical.get('pnl_without_largest_winner_usd', 0)}`",
        "",
        f"- правило: {payload['policy_ru']}",
        "- безопасность: только бумага; рабочие сделки, Telegram, риск и заявки не используются.",
        "",
    ]
    atomic_text(out / "WEATHERBUCK_2.md", "\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    source = read_json(args.outputs / SOURCE_FILENAME)
    prior = read_json(args.outputs / STATE_FILENAME)
    aviation = read_json(args.outputs / AVIATION_FILENAME)
    day_state = read_json(args.outputs / DAY_STATE_FILENAME)
    state, opened, observations = build(
        source,
        prior,
        aviation=aviation,
        day_state=day_state,
    )
    payload = report(state, source, opened, observations)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
