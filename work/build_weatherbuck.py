#!/usr/bin/env python3
"""WeatherBuck: isolated paper portfolio over a model-defined bucket zone."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from build_trajectory_edge_radar import fnum, read_json, read_jsonl, sell
from build_three_bucket_ladder import taker_fee
from pair_settlement import event_slug, read_cache
from settlement_guard import settlement_time_gate
from temperature_units import dimensional_integrity_reason, market_unit_for_station
from core.market_source_passports import (
    market_source_passport,
    physical_pass_source_check,
)


ROOT = REPO_ROOT
OUT = ROOT / "outputs"
TAIL_BYTES = 160 * 1024 * 1024
STAKE_PER_LEG_USD = 1.0
# The zone remains four buckets wide, but the prospective portfolio buys only
# the strongest leg. This prevents sequential city exposure from diluting a
# good transition while preserving every other bucket as a control candidate.
MAX_LEGS = 1
MODEL_ZONE_SIZE = 4
MAX_ENTRY_PRICE = 0.70
MAX_SPREAD = 0.15
MAX_MODEL_SPREAD_C = 4.0
MAX_RECONSTRUCTED_QUOTE_AGE_MINUTES = 70.0
MIN_EDGE = 0.02
CHEAP_PRICE = 0.15
MODEL_NAMES = ("herbie", "ifs", "aifs")
MODEL_FAMILY_DEFAULTS = {
    # Herbie is a delivery mechanism.  Until the underlying GFS/GEFS member is
    # declared by the source row, it must not be presented as an independent
    # forecast family beside another NOAA voice.
    "herbie": "NOAA_UNDECLARED_GFS_OR_GEFS",
    "ifs": "ECMWF_IFS",
    "aifs": "ECMWF_AIFS",
}
FLIP_PRONE_STATIONS = {
    "HKO", "RCSS", "RJTT", "RKPK", "RKSI", "RPLL", "WMKK",
    "ZBAA", "ZGSZ", "ZHHH", "ZSPD", "ZSQD", "ZUCK", "ZUUU",
}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(value, encoding="utf-8")
    os.replace(incoming, path)


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def band(row: dict[str, Any]) -> tuple[float | None, float | None] | None:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    value = features.get("bucket_interval_c") if isinstance(features.get("bucket_interval_c"), dict) else {}
    low, high = fnum(value.get("low")), fnum(value.get("high"))
    return None if low is None and high is None else (low, high)


def dimensional_blocker(row: dict[str, Any]) -> str:
    station = str(row.get("icao") or row.get("station") or "").upper()
    explicit_unit = str(row.get("market_unit") or "").upper()
    expected_unit = market_unit_for_station(station)
    if explicit_unit and explicit_unit not in {"C", "F"}:
        return "unsupported_market_temperature_unit"
    if explicit_unit and explicit_unit != expected_unit:
        return "market_temperature_unit_station_mismatch"

    interval = band(row)
    if interval is None:
        return "canonical_celsius_bucket_interval_missing"
    low, high = interval
    if low is not None and not -90.0 <= low <= 60.0:
        return "bucket_low_outside_physical_celsius_range"
    if high is not None and not -90.0 <= high <= 60.0:
        return "bucket_high_outside_physical_celsius_range"
    if low is not None and high is not None and low >= high:
        return "bucket_interval_not_increasing"

    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    if weather.get("date_aligned") is True:
        reason = dimensional_integrity_reason(
            station=station,
            market_unit=explicit_unit or expected_unit,
            current_c=weather.get("current_temp_c"),
            observed_c=weather.get("observed_max_c"),
            current_market=weather.get("current_temp_market_unit"),
            observed_market=weather.get("observed_max_market_unit"),
        )
        if reason:
            return reason
    return ""


def probability(row: dict[str, Any], values: list[float] | None = None) -> float | None:
    if values is None:
        features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
        value = features.get("exact_bucket_probability") if isinstance(features.get("exact_bucket_probability"), dict) else {}
        return fnum(value.get("probability"))
    interval = band(row)
    if interval is None or len(values) < 2:
        return None
    mean = sum(values) / len(values)
    sigma = max(0.75, max(values) - min(values), 0.5)
    low, high = interval
    root2 = math.sqrt(2.0)
    cdf = lambda value: 0.5 * (1.0 + math.erf((value - mean) / (sigma * root2)))
    return max(0.0, min(1.0, (1.0 if high is None else cdf(high)) - (0.0 if low is None else cdf(low))))


def band_center(row: dict[str, Any], model_center: float | None = None) -> float:
    value = band(row) or (None, None)
    low, high = value
    if low is not None and high is not None:
        return (low + high) / 2.0
    if low is not None:
        return low + 0.5
    if high is not None:
        return high - 0.5
    return model_center or 0.0


def market_mark(row: dict[str, Any]) -> float | None:
    ask, bid = fnum(row.get("best_ask")), fnum(row.get("best_bid"))
    if ask is not None and bid is not None:
        return (ask + bid) / 2.0
    return ask if ask is not None else bid


def executable(row: dict[str, Any], snapshot_at: datetime | None = None) -> tuple[bool, float | None, list[str]]:
    reasons: list[str] = []
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    entry, bid = fnum(fill.get("avg_price")), fnum(row.get("best_bid"))
    if row.get("fetch_status") != "ok":
        reasons.append("book_error")
    if not fill.get("fully_filled") or entry is None:
        reasons.append("one_dollar_fill_missing")
    elif not 0.005 <= entry <= MAX_ENTRY_PRICE:
        reasons.append("entry_outside_0_5_to_70c")
    if entry is not None and bid is not None and entry - bid > MAX_SPREAD:
        reasons.append("spread_above_15c")
    captured = parse_time(row.get("captured_at_utc"))
    if snapshot_at is not None and captured is not None:
        age = (snapshot_at - captured).total_seconds() / 60.0
        if age > MAX_RECONSTRUCTED_QUOTE_AGE_MINUTES:
            reasons.append("quote_older_than_70m")
    if not str(row.get("token_id") or ""):
        reasons.append("token_missing")
    return not reasons, entry, reasons


def model_snapshot(reference: dict[str, Any]) -> tuple[list[float], float | None, float | None, list[dict[str, Any]]]:
    features = reference.get("model_features") if isinstance(reference.get("model_features"), dict) else {}
    values: list[float] = []
    details: list[dict[str, Any]] = []
    for name in MODEL_NAMES:
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        value = fnum(item.get("adjusted_tmax_c") if name == "herbie" else item.get("tmax_c"))
        age = fnum(item.get("cycle_age_hours"))
        relation = str(item.get("relation") or "missing")
        fresh = value is not None and age is not None and -1.0 <= age <= 18.0 and relation not in {"missing", "cycle_missing", "stale"}
        family = str(
            item.get("source_family")
            or item.get("model_family")
            or MODEL_FAMILY_DEFAULTS[name]
        )
        details.append({
            "model": name,
            "source_family": family,
            "source_family_explicit": bool(
                item.get("source_family") or item.get("model_family")
            ),
            "value_c": value,
            "cycle_age_hours": age,
            "fresh": fresh,
        })
        if fresh:
            values.append(float(value))
    if not values:
        return [], None, None, details
    return values, sum(values) / len(values), max(values) - min(values), details


def band_order(item: dict[str, Any]) -> tuple[float, float]:
    low, high = band(item["row"]) or (None, None)
    return (-math.inf if low is None else low, math.inf if high is None else high)


def contiguous_zone(candidates: list[dict[str, Any]], size: int) -> list[dict[str, Any]]:
    ordered = sorted(candidates, key=band_order)
    width = min(size, len(ordered))
    windows = [ordered[index:index + width] for index in range(len(ordered) - width + 1)]
    return max(windows, key=lambda window: sum(float(item["probability"]) for item in window))


def choose(snapshot: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    blockers: list[str] = []
    yes = [row for row in snapshot if str(row.get("side") or "").upper() == "YES" and band(row) is not None]
    if not yes:
        return None, ["no_yes_buckets"]
    dimensional_errors = sorted({reason for row in yes if (reason := dimensional_blocker(row))})
    if dimensional_errors:
        return None, [f"dimensional_integrity:{reason}" for reason in dimensional_errors]
    reference = yes[0]
    values, model_center, model_spread, model_details = model_snapshot(reference)
    if len(values) < 2:
        blockers.append("fewer_than_two_models")
    if model_spread is not None and model_spread > MAX_MODEL_SPREAD_C:
        blockers.append("model_spread_above_4c")

    snapshot_times = [value for row in yes if (value := parse_time(row.get("captured_at_utc"))) is not None]
    snapshot_at = max(snapshot_times, default=None)
    candidates = []
    for row in yes:
        p = probability(row, values)
        ok, entry, reasons = executable(row, snapshot_at)
        weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
        observed = fnum(weather.get("observed_max_c")) if weather.get("date_aligned") is True else None
        closeout = bool(weather.get("closeout_mode")) or str(weather.get("day_state") or "") == "PEAK_LOCKED"
        low, high = band(row) or (None, None)
        physical_source = physical_pass_source_check(row)
        if (
            physical_source["physical_pass_allowed"]
            and observed is not None
            and high is not None
            and observed >= high
        ):
            reasons = [*reasons, "physically_passed_before_entry"]
            ok = False
        elif closeout and observed is not None and low is not None and observed < low:
            reasons = [*reasons, "peak_locked_below_before_entry"]
            ok = False
        if p is None:
            reasons = [*reasons, "model_probability_missing"]
        candidates.append({
            "row": row, "probability": p, "entry": entry,
            "edge": None if p is None or entry is None else p - entry,
            "executable": ok and p is not None, "reasons": reasons,
            "center_c": band_center(row, model_center),
        })
    with_probability = [item for item in candidates if item["probability"] is not None]
    if len(with_probability) < 3:
        blockers.append("fewer_than_three_model_buckets")
    if blockers:
        return None, blockers

    model_zone = contiguous_zone(with_probability, MODEL_ZONE_SIZE)
    market_ranked = sorted(
        [item for item in candidates if market_mark(item["row"]) is not None],
        key=lambda item: -float(market_mark(item["row"]) or 0.0),
    )[:MODEL_ZONE_SIZE]
    market_tokens = {str(item["row"].get("token_id")) for item in market_ranked}
    overlap = sum(str(item["row"].get("token_id")) in market_tokens for item in model_zone)
    alignment = "STRONG" if overlap >= 3 else "PARTIAL" if overlap >= 1 else "DISAGREEMENT"

    eligible = [item for item in model_zone if item["executable"] and item["edge"] is not None]
    positive = [item for item in eligible if float(item["edge"]) >= MIN_EDGE]
    if not positive:
        return None, ["no_positive_model_edge_in_zone"]

    for item in eligible:
        cheap_bonus = 0.08 if float(item["entry"]) <= CHEAP_PRICE and float(item["edge"]) >= MIN_EDGE else 0.0
        market_bonus = 0.02 if str(item["row"].get("token_id")) in market_tokens else 0.0
        item["score"] = float(item["edge"]) * 100.0 + float(item["probability"]) * 10.0 + cheap_bonus * 100.0 + market_bonus * 100.0
    selected = sorted(positive, key=lambda item: (-float(item["score"]), item["center_c"]))[:MAX_LEGS]
    if not selected:
        return None, ["selected_zone_not_tradeable"]

    legs = []
    for rank, item in enumerate(selected, 1):
        row = item["row"]
        entry = float(item["entry"])
        fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
        shares = fnum(fill.get("shares_filled") or fill.get("shares")) or STAKE_PER_LEG_USD / entry
        low, high = band(row) or (None, None)
        legs.append({
            "rank": rank, "bucket": row.get("bucket_label"), "token_id": str(row.get("token_id")),
            "interval_low_c": low, "interval_high_c": high,
            "entry_avg_ask": entry, "entry_bid": fnum(row.get("best_bid")), "shares": shares,
            "entry_quote_at_utc": row.get("captured_at_utc"),
            "entry_quote_age_minutes": round((snapshot_at - parse_time(row.get("captured_at_utc"))).total_seconds() / 60.0, 3) if snapshot_at and parse_time(row.get("captured_at_utc")) else None,
            "entry_taker_fee_usd": taker_fee(shares, entry),
            "entry_model_probability": round(float(item["probability"]), 6),
            "entry_model_edge": round(float(item["edge"]), 6),
            "selection_score": round(float(item["score"]), 4),
            "cheap_opportunity": entry <= CHEAP_PRICE,
            "selection_reason": "CHEAP_MODEL_VALUE" if entry <= CHEAP_PRICE else "MODEL_ZONE_VALUE",
            "status": "OPEN", "invalid_streak": 0, "event_url": row.get("event_url"),
        })
    station = str(reference.get("icao") or "")
    date = str(reference.get("local_date") or "")
    source_passport = market_source_passport(
        station,
        city=reference.get("city"),
        event_url=reference.get("event_url"),
    )
    for leg in legs:
        leg["exposure_key"] = f"{date}|{station}|{leg['token_id']}|YES"
        leg["trace_id"] = f"weatherbuck|{date}|{station}|{leg['token_id']}"
    entry_fees = sum(float(leg["entry_taker_fee_usd"]) for leg in legs)
    return {
        "schema_version": "weatherbuck_case_v2", "case_key": f"{station}|{date}",
        "station": station, "city": reference.get("city"), "date": date,
        "opened_at_utc": snapshot_at.isoformat() if snapshot_at else reference.get("captured_at_utc"), "event_url": reference.get("event_url"),
        "model_values_c": values, "model_center_c": model_center, "model_spread_c": model_spread,
        "model_snapshot": model_details, "model_set": list(MODEL_NAMES),
        "model_family_contract": {
            "families": [detail["source_family"] for detail in model_details],
            "herbie_requires_underlying_family_before_combining_with_gefs": True,
            "weighting_status": "equal_weight_baseline_only_until_closed_case_comparison",
        },
        "model_zone": [item["row"].get("bucket_label") for item in model_zone],
        "market_zone": [item["row"].get("bucket_label") for item in market_ranked],
        "zone_overlap": overlap, "zone_alignment": alignment,
        "research_cohort": "MARKET_CONFIRMED" if alignment in {"STRONG", "PARTIAL"} else "MODEL_ONLY",
        "flip_prone_cohort": station in FLIP_PRONE_STATIONS,
        "market_source_passport": source_passport.to_dict(),
        "source_role_contract": {
            "forecast": "Herbie/IFS/AIFS estimate future Tmax and bucket probability only",
            "operational_observation": "live weather facts may invalidate a physically passed bucket only",
            "settlement": "official market-named source closes and scores the case only",
            "roles_must_not_override_each_other": True,
        },
        "legs": legs, "entry_cash_usd": len(legs) * STAKE_PER_LEG_USD,
        "entry_taker_fees_usd": entry_fees,
        "entry_total_cost_usd": len(legs) * STAKE_PER_LEG_USD + entry_fees,
        "status": "OPEN", "depth_observations": 0,
        "telegram_sent": False, "live_order_allowed": False,
    }, []


def contains(value: float, low: float | None, high: float | None) -> bool:
    return (low is None or value >= low) and (high is None or value < high)


def update_case(case: dict[str, Any], snapshot: list[dict[str, Any]]) -> None:
    by_token = {str(row.get("token_id")): row for row in snapshot if row.get("token_id")}
    at = max((str(row.get("captured_at_utc") or "") for row in snapshot), default="")
    if at < str(case.get("opened_at_utc") or ""):
        return
    reference = snapshot[0] if snapshot else {}
    weather = reference.get("weather_facts") if isinstance(reference.get("weather_facts"), dict) else {}
    observed = fnum(weather.get("observed_max_c")) if weather.get("date_aligned") is True else None
    closeout = bool(weather.get("closeout_mode")) or str(weather.get("day_state") or "") == "PEAK_LOCKED"
    physical_source = physical_pass_source_check(
        reference,
        market_station=case.get("station"),
        city=case.get("city"),
        event_url=case.get("event_url"),
    )
    case["latest_physical_pass_source_check"] = physical_source
    changed = False
    for leg in case.get("legs", []):
        if leg.get("status") != "OPEN" or str(leg.get("token_id")) not in by_token:
            continue
        row = by_token[str(leg["token_id"])]
        full, average, _ = sell(row.get("bids_top"), float(leg["shares"]))
        if full and average is not None:
            fee = taker_fee(float(leg["shares"]), average)
            proceeds = float(leg["shares"]) * average - fee
            leg["latest_exit_avg_bid"] = round(average, 6)
            leg["latest_net_proceeds_usd"] = round(proceeds, 6)
            leg["latest_exit_at_utc"] = at
            bids = row.get("bids_top") if isinstance(row.get("bids_top"), list) else []
            leg["latest_exit_execution"] = {
                "captured_at_utc": at,
                "book_hash": row.get("book_hash"),
                "best_bid": fnum(row.get("best_bid")),
                "average_exit_bid": round(average, 6),
                "visible_bid_depth_shares": round(
                    sum(
                        fnum(level.get("size")) or 0.0
                        for level in bids
                        if isinstance(level, dict)
                    ),
                    8,
                ),
                "bid_depth_usd": fnum(row.get("bid_depth_usd")),
                "bids_top": json.loads(json.dumps(bids)),
                "requested_shares": float(leg["shares"]),
                "fully_filled": True,
                "exit_fee_usd": round(fee, 8),
                "net_proceeds_usd": round(proceeds, 6),
                "proof": "sequential_visible_bid_levels",
            }
            if proceeds > (fnum(leg.get("peak_net_proceeds_usd")) or 0.0):
                leg["peak_net_proceeds_usd"] = round(proceeds, 6)
                leg["peak_at_utc"] = at
                leg["peak_exit_execution"] = json.loads(
                    json.dumps(leg["latest_exit_execution"])
                )
            changed = True
        low, high = fnum(leg.get("interval_low_c")), fnum(leg.get("interval_high_c"))
        reason = None
        if (
            physical_source["physical_pass_allowed"]
            and observed is not None
            and high is not None
            and observed >= high
        ):
            reason = "PHYSICALLY_PASSED"
        elif closeout and observed is not None and low is not None and observed < low:
            reason = "PEAK_LOCKED_BELOW_BUCKET"
        else:
            current_values, _, _, _ = model_snapshot(row)
            p = probability(row, current_values)
            features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
            relations = [str((features.get(name) or {}).get("relation") or "") for name in ("herbie", "ifs", "aifs")]
            invalid = p is not None and p < 0.03 and sum(value == "against" for value in relations) >= 2
            leg["invalid_streak"] = int(leg.get("invalid_streak") or 0) + 1 if invalid else 0
            if leg["invalid_streak"] >= 2:
                reason = "MODEL_ZONE_INVALIDATED_TWICE"
        if reason and full and average is not None:
            leg["status"] = "EXITED"
            leg["exit_reason"] = reason
            leg["exit_at_utc"] = at
            leg["exit_avg_bid"] = round(average, 6)
            leg["exit_net_proceeds_usd"] = leg["latest_net_proceeds_usd"]
    if changed:
        case["depth_observations"] = int(case.get("depth_observations") or 0) + 1
        case["latest_at_utc"] = at
    proceeds = 0.0
    complete = True
    for leg in case.get("legs", []):
        value = fnum(leg.get("exit_net_proceeds_usd")) if leg.get("status") == "EXITED" else fnum(leg.get("latest_net_proceeds_usd"))
        if value is None:
            complete = False
            break
        proceeds += value
    if complete:
        case["dynamic_mark_pnl_usd"] = round(proceeds - float(case["entry_total_cost_usd"]), 6)
    if all(leg.get("status") == "EXITED" for leg in case.get("legs", [])):
        case["status"] = "DYNAMICALLY_CLOSED"


def minute_key(row: dict[str, Any]) -> tuple[str, str, str]:
    stamp = str(row.get("captured_at_utc") or "")
    return stamp[:16], str(row.get("icao") or ""), str(row.get("local_date") or "")


def reconstructed_snapshots(rows: Iterable[dict[str, Any]]) -> Iterable[list[dict[str, Any]]]:
    latest: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    group_key: tuple[str, str, str] | None = None
    changes: list[dict[str, Any]] = []
    for row in rows:
        key = minute_key(row)
        if group_key is not None and key != group_key:
            station_date = (group_key[1], group_key[2])
            bucket = latest.setdefault(station_date, {})
            for item in changes:
                if item.get("token_id"):
                    bucket[str(item["token_id"])] = item
            yield list(bucket.values())
            changes = []
        group_key = key
        changes.append(row)
    if group_key is not None:
        station_date = (group_key[1], group_key[2])
        bucket = latest.setdefault(station_date, {})
        for item in changes:
            if item.get("token_id"):
                bucket[str(item["token_id"])] = item
        yield list(bucket.values())


def build(
    rows: Iterable[dict[str, Any]], dates: set[str], prior: dict[str, Any], *,
    initialize_latest: bool = False, closed_market_keys: set[str] | None = None,
    allow_new_cases: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    closed_market_keys = closed_market_keys or set()
    cases = prior.get("cases", {}) if prior.get("schema_version") == "weatherbuck_state_v2" else {}
    started_at = str(prior.get("research_started_at_utc") or datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    prospective_cutoff = datetime.fromisoformat(started_at.replace("Z", "+00:00")) - timedelta(minutes=5)
    for case in cases.values():
        if not case.get("cohort_mode"):
            case["cohort_mode"] = "REPLAY_BACKFILL"
    opened: list[dict[str, Any]] = []
    screen: Counter = Counter()
    stream: Iterable[list[dict[str, Any]]] = reconstructed_snapshots(rows)
    if initialize_latest:
        latest: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for snapshot in stream:
            if snapshot:
                latest[(str(snapshot[0].get("icao") or ""), str(snapshot[0].get("local_date") or ""))] = snapshot
        stream = latest.values()
    for snapshot in stream:
        if not snapshot:
            continue
        date = str(snapshot[0].get("local_date") or "")
        if date not in dates:
            continue
        key = f"{snapshot[0].get('icao')}|{date}"
        if key not in cases:
            if key in closed_market_keys:
                screen["official_market_already_closed"] += 1
                continue
            case, blockers = choose(snapshot)
            if case is None:
                screen.update(blockers)
                continue
            opened_at = datetime.fromisoformat(str(case["opened_at_utc"]).replace("Z", "+00:00"))
            if not initialize_latest and opened_at < prospective_cutoff:
                screen["historical_snapshot_not_prospective"] += 1
                continue
            if not allow_new_cases:
                # Control-observation is deliberately non-invasive: retain the
                # observation in the screen census, but never create a new
                # dollar paper position.
                screen["control_observation_candidate"] += 1
                continue
            cases[key] = case
            case["cohort_mode"] = "PROSPECTIVE"
            opened.append(json.loads(json.dumps(case)))
        update_case(cases[key], snapshot)
    return {
        "schema_version": "weatherbuck_state_v2",
        "research_started_at_utc": started_at,
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cases": cases,
    }, opened, screen


def confirmed_closed_market_keys(
    out: Path,
    dates: set[str],
    *,
    now: datetime | None = None,
) -> set[str]:
    keys: set[str] = set()
    for date in dates:
        payload = read_json(out / f"weather_city_passports_{date}.json")
        for row in payload.get("rows", []):
            if not isinstance(row, dict):
                continue
            station = str(row.get("station") or "")
            gate = settlement_time_gate(station, date, now=now)
            if (
                station
                and gate["allowed"]
                and row.get("official_source_status") == "confirmed"
                and row.get("audit_status") == "closed"
            ):
                keys.add(f"{station}|{date}")
    return keys


def clear_unconfirmed_settlement(case: dict[str, Any]) -> None:
    for field in (
        "settlement_status", "settlement_truth_c", "settlement_source",
        "hold_settlement_pnl_usd", "dynamic_settlement_pnl_usd",
    ):
        case.pop(field, None)
    legs = case.get("legs", [])
    case["status"] = "DYNAMICALLY_CLOSED" if legs and all(leg.get("status") == "EXITED" for leg in legs) else "OPEN"


def apply_settlements(
    state: dict[str, Any],
    out: Path,
    *,
    now: datetime | None = None,
) -> None:
    passports: dict[str, dict[str, dict[str, Any]]] = {}
    market_cache = read_cache(out)
    for case in state.get("cases", {}).values():
        date, station = str(case.get("date") or ""), str(case.get("station") or "")
        source_passport = market_source_passport(
            station,
            city=case.get("city"),
            event_url=case.get("event_url"),
        )
        settlement_station = source_passport.settlement_station or station
        case["market_source_passport"] = source_passport.to_dict()
        case["settlement_source_station"] = settlement_station
        if date not in passports:
            payload = read_json(out / f"weather_city_passports_{date}.json")
            passports[date] = best_passports_by_station(payload.get("rows", []))
        passport = passports[date].get(settlement_station, {})
        gate = settlement_time_gate(settlement_station, date, now=now)
        case["settlement_gate"] = gate
        market_record = market_cache.get(event_slug(case.get("event_url")))
        if apply_resolved_market_settlement(case, market_record):
            continue
        if not gate["allowed"]:
            clear_unconfirmed_settlement(case)
            continue
        truth = fnum(passport.get("source_lag_official_max_c"))
        if truth is None:
            truth = fnum(passport.get("observed_max_c"))
        if truth is None or passport.get("official_source_status") != "confirmed" or passport.get("audit_status") != "closed":
            clear_unconfirmed_settlement(case)
            continue
        hold_payout = sum(float(leg["shares"]) for leg in case.get("legs", []) if contains(truth, fnum(leg.get("interval_low_c")), fnum(leg.get("interval_high_c"))))
        dynamic_payout = 0.0
        for leg in case.get("legs", []):
            if leg.get("status") == "EXITED":
                dynamic_payout += fnum(leg.get("exit_net_proceeds_usd")) or 0.0
            elif contains(truth, fnum(leg.get("interval_low_c")), fnum(leg.get("interval_high_c"))):
                dynamic_payout += float(leg["shares"])
        case["settlement_status"] = "SETTLED"
        case["settlement_truth_c"] = truth
        case["settlement_source"] = passport.get("official_provider")
        case["hold_settlement_pnl_usd"] = round(hold_payout - float(case["entry_total_cost_usd"]), 6)
        case["dynamic_settlement_pnl_usd"] = round(dynamic_payout - float(case["entry_total_cost_usd"]), 6)
        case["status"] = "SETTLED"


def apply_resolved_market_settlement(case: dict[str, Any], record: Any) -> bool:
    """Settle from final Polymarket token payouts when the full event is resolved."""
    if not isinstance(record, dict) or record.get("resolution_status") != "resolved":
        return False
    token_prices = record.get("token_settlements")
    legs = case.get("legs")
    if not isinstance(token_prices, dict) or not isinstance(legs, list) or not legs:
        return False
    selected_prices: dict[str, float] = {}
    for leg in legs:
        if not isinstance(leg, dict):
            return False
        token = str(leg.get("token_id") or "")
        if token not in token_prices:
            return False
        try:
            selected_prices[token] = float(token_prices[token])
        except (TypeError, ValueError):
            return False

    hold_payout = sum(
        float(leg.get("shares") or 0.0) * selected_prices[str(leg.get("token_id") or "")]
        for leg in legs
    )
    dynamic_payout = 0.0
    for leg in legs:
        if leg.get("status") == "EXITED":
            dynamic_payout += fnum(leg.get("exit_net_proceeds_usd")) or 0.0
        else:
            dynamic_payout += (
                float(leg.get("shares") or 0.0)
                * selected_prices[str(leg.get("token_id") or "")]
            )
    entry_cost = float(case.get("entry_total_cost_usd") or 0.0)
    case["settlement_status"] = "SETTLED"
    case["settlement_source"] = "Polymarket resolved token outcomes"
    case["settlement_evidence"] = "polymarket_resolved_token_outcomes"
    case["settled_at_utc"] = record.get("closed_time") or record.get("checked_at_utc")
    case["settlement_token_prices"] = selected_prices
    case["hold_settlement_pnl_usd"] = round(hold_payout - entry_cost, 6)
    case["dynamic_settlement_pnl_usd"] = round(dynamic_payout - entry_cost, 6)
    case["status"] = "SETTLED"
    return True


def passport_quality(row: dict[str, Any]) -> tuple[int, int, int]:
    """Prefer a closed, confirmed passport with an explicit official maximum."""
    truth = fnum(row.get("source_lag_official_max_c"))
    if truth is None:
        truth = fnum(row.get("observed_max_c"))
    return (
        int(row.get("audit_status") == "closed"),
        int(row.get("official_source_status") == "confirmed"),
        int(truth is not None),
    )


def best_passports_by_station(rows: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Collapse duplicates without allowing a weaker row to win by file order."""
    selected: dict[str, dict[str, Any]] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        station = str(raw.get("station") or "").upper()
        if not station:
            continue
        current = selected.get(station)
        if current is None or passport_quality(raw) > passport_quality(current):
            selected[station] = raw
    return selected


def settled_dynamic_pnl(case: dict[str, Any]) -> float | None:
    if case.get("settlement_status") == "SETTLED":
        return fnum(case.get("dynamic_settlement_pnl_usd")) or 0.0
    return None


def early_exit_pnl(case: dict[str, Any]) -> float | None:
    """Completed early paper exit, kept separate from official settlement.

    This is a compatibility API for the independent market-first paper report.
    It never treats an open mark as a closed result.
    """
    if (
        case.get("settlement_status") != "SETTLED"
        and case.get("status") == "DYNAMICALLY_CLOSED"
    ):
        return fnum(case.get("dynamic_mark_pnl_usd")) or 0.0
    return None


def closed_paper_pnl(case: dict[str, Any]) -> float | None:
    """Prefer official settlement; otherwise return a completed paper exit."""
    official = settled_dynamic_pnl(case)
    return official if official is not None else early_exit_pnl(case)


def model_expected_pnl(case: dict[str, Any]) -> float:
    expected_payout = sum(float(leg["entry_model_probability"]) * float(leg["shares"]) for leg in case.get("legs", []))
    return expected_payout - float(case.get("entry_total_cost_usd") or 0.0)


def cumulative_summary(state: dict[str, Any]) -> dict[str, Any]:
    rows = sorted(
        state.get("cases", {}).values(),
        key=lambda case: (str(case.get("date")), str(case.get("city"))),
    )
    settled = [case for case in rows if case.get("settlement_status") == "SETTLED"]
    early_exits = [case for case in rows if early_exit_pnl(case) is not None]
    pnl_values = [settled_dynamic_pnl(case) or 0.0 for case in settled]
    early_exit_values = [early_exit_pnl(case) or 0.0 for case in early_exits]
    closed_values = [
        closed_paper_pnl(case) or 0.0
        for case in rows
        if closed_paper_pnl(case) is not None
    ]
    positive = [value for value in closed_values if value > 0]
    official_positive = [value for value in pnl_values if value > 0]
    by_date: dict[str, dict[str, Any]] = {}
    for date in sorted({str(case.get("date") or "") for case in rows}):
        dated = [case for case in rows if str(case.get("date") or "") == date]
        dated_settled = [case for case in dated if case.get("settlement_status") == "SETTLED"]
        dated_pnl = [settled_dynamic_pnl(case) or 0.0 for case in dated_settled]
        dated_early = [
            early_exit_pnl(case) or 0.0
            for case in dated
            if early_exit_pnl(case) is not None
        ]
        dated_closed = [
            closed_paper_pnl(case) or 0.0
            for case in dated
            if closed_paper_pnl(case) is not None
        ]
        by_date[date] = {
            "cases": len(dated),
            "settled_cases": len(dated_settled),
            "early_exit_cases": len(dated_early),
            "closed_paper_cases": len(dated_closed),
            "wins": sum(value > 0 for value in dated_pnl),
            "losses": sum(value < 0 for value in dated_pnl),
            "dynamic_pnl_usd": round(sum(dated_pnl), 6),
            "early_exit_pnl_usd": round(sum(dated_early), 6),
            "closed_paper_pnl_usd": round(sum(dated_closed), 6),
        }
    return {
        "research_started_at_utc": state.get("research_started_at_utc"),
        "cases": len(rows),
        "legs": sum(len(case.get("legs", [])) for case in rows),
        "entry_cash_usd": round(sum(float(case.get("entry_cash_usd") or 0.0) for case in rows), 2),
        "settled_cases": len(settled),
        "early_exit_cases": len(early_exits),
        "closed_paper_cases": len(closed_values),
        "open_or_unsettled_cases": len(rows) - len(settled),
        "open_cases": sum(
            case.get("settlement_status") != "SETTLED"
            and case.get("status") != "DYNAMICALLY_CLOSED"
            for case in rows
        ),
        "wins": sum(value > 0 for value in pnl_values),
        "losses": sum(value < 0 for value in pnl_values),
        "flat": sum(value == 0 for value in pnl_values),
        "dynamic_pnl_usd": round(sum(pnl_values), 6),
        "early_exit_pnl_usd": round(sum(early_exit_values), 6),
        "closed_paper_pnl_usd": round(sum(closed_values), 6),
        "closed_paper_wins": sum(value > 0 for value in closed_values),
        "closed_paper_losses": sum(value < 0 for value in closed_values),
        "dynamic_pnl_without_largest_winner_usd": round(
            sum(pnl_values) - (max(official_positive) if official_positive else 0.0),
            6,
        ),
        "closed_paper_pnl_without_largest_winner_usd": round(
            sum(closed_values) - (max(positive) if positive else 0.0),
            6,
        ),
        "hold_to_settlement_pnl_usd": round(
            sum(float(case.get("hold_settlement_pnl_usd") or 0.0) for case in settled),
            6,
        ),
        "by_date": by_date,
    }


def report(state: dict[str, Any], dates: set[str], opened: list[dict[str, Any]], screen: Counter) -> dict[str, Any]:
    rows = sorted((case for case in state["cases"].values() if str(case.get("date")) in dates), key=lambda case: (str(case.get("date")), str(case.get("city"))))
    settled = [case for case in rows if case.get("settlement_status") == "SETTLED"]
    open_with_mark = [case for case in rows if case.get("settlement_status") != "SETTLED" and fnum(case.get("dynamic_mark_pnl_usd")) is not None]
    summary = {
        "schema_version": "weatherbuck_summary_v2", "generated_at_utc": state["updated_at_utc"],
        "dates": sorted(dates), "cases": len(rows), "opened_this_run": len(opened),
        "legs": sum(len(case.get("legs", [])) for case in rows),
        "cash_staked_usd": round(sum(float(case.get("entry_cash_usd") or 0.0) for case in rows), 2),
        "cheap_legs": sum(bool(leg.get("cheap_opportunity")) for case in rows for leg in case.get("legs", [])),
        "flip_prone_cases": sum(bool(case.get("flip_prone_cohort")) for case in rows),
        "settled_cases": len(settled),
        "settled_dynamic_pnl_usd": round(sum(settled_dynamic_pnl(case) or 0.0 for case in settled), 6),
        "hold_settlement_pnl_usd": round(sum(float(case.get("hold_settlement_pnl_usd") or 0.0) for case in settled), 6),
        "open_liquidation_mark_pnl_usd": round(sum(float(case.get("dynamic_mark_pnl_usd") or 0.0) for case in open_with_mark), 6),
        "model_expected_pnl_usd_uncalibrated": round(sum(model_expected_pnl(case) for case in rows), 6),
        "prospective_cases": sum(case.get("cohort_mode") == "PROSPECTIVE" for case in rows),
        "replay_backfill_cases": sum(case.get("cohort_mode") == "REPLAY_BACKFILL" for case in rows),
        "market_confirmed_cases": sum(case.get("research_cohort") == "MARKET_CONFIRMED" for case in rows),
        "model_only_cases": sum(case.get("research_cohort") == "MODEL_ONLY" for case in rows),
        "cash_staked_by_research_cohort_usd": {
            cohort: round(sum(float(case.get("entry_cash_usd") or 0.0) for case in rows if case.get("research_cohort") == cohort), 2)
            for cohort in ("MARKET_CONFIRMED", "MODEL_ONLY")
        },
        "settled_pnl_by_research_cohort_usd": {
            cohort: round(sum(settled_dynamic_pnl(case) or 0.0 for case in settled if case.get("research_cohort") == cohort), 6)
            for cohort in ("MARKET_CONFIRMED", "MODEL_ONLY")
        },
        "entry_without_exit_bid_legs": sum(bool(leg.get("entry_without_exit_bid")) for case in rows for leg in case.get("legs", [])),
        "screen_reasons": dict(screen.most_common()),
        "policy": "$1 on one best YES bucket per city; contiguous 4-bucket zone is research context only; at least two fresh values among Herbie/IFS/AIFS; cheap supported buckets retained",
        "safety": "independent paper research only; no Telegram, arbiter, live, risk, or order changes",
    }
    return {"summary": summary, "cumulative": cumulative_summary(state), "rows": rows}


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / "weatherbuck_state.json", state)
    atomic_json(out / "WEATHERBUCK.json", payload)
    atomic_json(out / "WEATHERBUCK_CUMULATIVE.json", payload["cumulative"])
    if opened:
        with (out / "weatherbuck_journal.jsonl").open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    flat = []
    for case in payload["rows"]:
        flat.append({
            "date": case.get("date"), "city": case.get("city"), "station": case.get("station"),
            "buckets": "/".join(str(leg.get("bucket")) for leg in case.get("legs", [])),
            "entry_prices": "/".join(str(leg.get("entry_avg_ask")) for leg in case.get("legs", [])),
            "model_zone": "/".join(str(value) for value in case.get("model_zone", [])),
            "market_zone": "/".join(str(value) for value in case.get("market_zone", [])),
            "alignment": case.get("zone_alignment"), "flip_prone": case.get("flip_prone_cohort"),
            "research_cohort": case.get("research_cohort"),
            "cohort": case.get("cohort_mode"), "status": case.get("status"),
            "settled_dynamic_pnl_usd": settled_dynamic_pnl(case),
            "open_liquidation_mark_pnl_usd": case.get("dynamic_mark_pnl_usd"),
            "model_expected_pnl_usd_uncalibrated": round(model_expected_pnl(case), 6),
        })
    fields = list(flat[0]) if flat else ["city"]
    csv_path = out / "WEATHERBUCK.csv"
    incoming_csv = csv_path.with_name(csv_path.name + ".incoming")
    with incoming_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(flat)
    os.replace(incoming_csv, csv_path)
    summary = payload["summary"]
    cumulative = payload["cumulative"]
    lines = [
        "# WeatherBuck", "",
        "## Накопительный результат", "",
        f"- случаев: `{cumulative['cases']}`",
        f"- официально закрыто: `{cumulative['settled_cases']}`",
        f"- побед / поражений: `{cumulative['wins']} / {cumulative['losses']}`",
        f"- результат после расходов: `${cumulative['dynamic_pnl_usd']}`",
        f"- удержание до официального исхода: `${cumulative['hold_to_settlement_pnl_usd']}`",
        "", "## Текущее окно", "",
        f"- cases: `{summary['cases']}`", f"- legs: `{summary['legs']}`",
        f"- cash staked: `${summary['cash_staked_usd']}`", f"- cheap legs: `{summary['cheap_legs']}`",
        f"- settled dynamic PnL: `${summary['settled_dynamic_pnl_usd']}`",
        f"- open liquidation mark (not a result): `${summary['open_liquidation_mark_pnl_usd']}`",
        f"- safety: `{summary['safety']}`", "",
        "| City/date | Cohort | Model zone | Bought | Prices | Alignment | Flip | Settled/mark |",
        "|---|---|---|---|---|---|---|---:|",
    ]
    for row in flat:
        result = row["settled_dynamic_pnl_usd"] if row["settled_dynamic_pnl_usd"] is not None else row["open_liquidation_mark_pnl_usd"]
        lines.append(f"| {row['city']} {row['date']} | {row['cohort']} | {row['model_zone']} | {row['buckets']} | {row['entry_prices']} | {row['alignment']} | {row['flip_prone']} | {result} |")
    atomic_text(out / "WEATHERBUCK.md", "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--full-history", action="store_true")
    parser.add_argument("--control-observation", action="store_true")
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    dates = set(args.dates or [(today + timedelta(days=offset)).isoformat() for offset in (0, 1, 2)])
    journal_days = sorted({today - timedelta(days=1), today, today + timedelta(days=1)})
    max_bytes = None if args.full_history else TAIL_BYTES
    rows = (row for day in journal_days for row in (read_jsonl(args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl", max_bytes) or []))
    prior = read_json(args.outputs / "weatherbuck_state.json")
    initialize_latest = not bool(prior.get("cases"))
    state, opened, screen = build(
        rows,
        dates,
        prior,
        initialize_latest=initialize_latest,
        closed_market_keys=confirmed_closed_market_keys(args.outputs, dates),
        allow_new_cases=not args.control_observation,
    )
    apply_settlements(state, args.outputs)
    payload = report(state, dates, opened, screen)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
