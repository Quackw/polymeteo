#!/usr/bin/env python3
"""Build causal, research-only weather dynamics diagnostics.

The artifact is deliberately isolated from the strategy arbiter, Telegram and
order code.  Historical outcomes are used only by the walk-forward evaluator;
features at a decision timestamp are restricted to records available by then.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import sys
from collections import defaultdict, deque
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_heating_strength_remaining_gain_radar import (
    BOOK_DIR,
    SAFETY,
    atomic_json,
    fnum,
    heating_features,
    observation_from_row,
    parse_time,
    snapshot_key,
)

OUT_DIR = ROOT / "outputs" / "research" / "weather_dynamics"
CALIBRATION_DIR = ROOT / "inputs" / "herbie" / "calibration"
HERBIE_HISTORY = ROOT / "outputs" / "herbie_cycle_history.jsonl"
SCHEMA_VERSION = "weather_dynamics_research_v2"
MIN_PASSPORT_HISTORY = 20
MIN_HEATING_EPISODES = 8
FINALIZED_HEATING_EPISODES = OUT_DIR / "heating_episodes_finalized.jsonl"
DEFAULT_BOOK_TAIL_MB = 24
MAX_OBSERVATIONS_PER_MARKET = 48


def _median(values: Iterable[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None]
    return round(statistics.median(clean), 4) if clean else None


def _first_number(*values: Any) -> float | None:
    for value in values:
        number = fnum(value)
        if number is not None:
            return number
    return None


def _nested(mapping: dict[str, Any], *path: str) -> Any:
    value: Any = mapping
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _candidate_number(row: dict[str, Any], names: Iterable[str]) -> float | None:
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    for name in names:
        value = _first_number(weather.get(name), row.get(name), _nested(row, "weather", name))
        if value is not None:
            return value
    return None


def _circular_delta(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None:
        return None
    return round((current - previous + 180.0) % 360.0 - 180.0, 3)


def _cardinal(degrees: float | None) -> str | None:
    if degrees is None:
        return None
    points = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return points[int((degrees % 360.0 + 22.5) // 45.0) % 8]


def _relative_humidity(temp_c: float | None, dewpoint_c: float | None) -> float | None:
    if temp_c is None or dewpoint_c is None:
        return None
    # Magnus approximation is sufficiently accurate for this diagnostic layer.
    numerator = math.exp((17.625 * dewpoint_c) / (243.04 + dewpoint_c))
    denominator = math.exp((17.625 * temp_c) / (243.04 + temp_c))
    return round(max(0.0, min(100.0, 100.0 * numerator / denominator)), 2)


def enrich_observation(observation: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    """Attach optional physical fields without changing the shared observation parser."""
    enriched = dict(observation)
    enriched.update({
        "wind_direction_deg": _candidate_number(row, (
            "wind_direction_deg", "wind_direction_degrees", "wind_dir_deg", "wind_degrees",
        )),
        "wind_gust_knots": _candidate_number(row, ("wind_gust_knots", "wind_gust_kt", "gust_knots")),
        "onshore_wind_from_deg": _candidate_number(row, (
            "onshore_wind_from_deg", "sea_breeze_wind_from_deg",
        )),
        "shortwave_w_m2": _candidate_number(row, (
            "shortwave_radiation_w_m2", "shortwave_w_m2", "solar_radiation_w_m2", "ghi_w_m2",
        )),
        "dewpoint_c": _candidate_number(row, ("dewpoint_c", "dew_point_c", "dewpoint_temperature_c")),
        "relative_humidity_pct": _candidate_number(row, (
            "relative_humidity_pct", "relative_humidity", "humidity_pct",
        )),
        "precip_rate_mm_h": _candidate_number(row, (
            "precip_rate_mm_h", "precipitation_rate_mm_h", "rain_rate_mm_h",
        )),
        "precip_accumulation_mm": _candidate_number(row, (
            "precip_accumulation_mm", "precipitation_mm", "rain_mm",
        )),
        "temperature_850hpa_c": _candidate_number(row, (
            "temperature_850hpa_c", "temp_850hpa_c", "t850_c",
        )),
        "boundary_layer_height_m": _candidate_number(row, (
            "boundary_layer_height_m", "pbl_height_m", "pblh_m",
        )),
    })
    if enriched["relative_humidity_pct"] is None:
        enriched["relative_humidity_pct"] = _relative_humidity(
            fnum(enriched.get("temperature_c")), enriched["dewpoint_c"]
        )
        enriched["relative_humidity_derived"] = enriched["relative_humidity_pct"] is not None
    else:
        enriched["relative_humidity_derived"] = False
    return enriched


def physical_dynamics(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe five physical controls using only evidence available as-of the latest row."""
    latest = observations[-1]
    previous = observations[-2] if len(observations) >= 2 else {}
    elapsed_h = (
        (latest["at"] - previous["at"]).total_seconds() / 3600.0
        if previous.get("at") and latest.get("at") else None
    )

    wind_dir = fnum(latest.get("wind_direction_deg"))
    previous_wind_dir = fnum(previous.get("wind_direction_deg"))
    onshore_from = fnum(latest.get("onshore_wind_from_deg"))
    onshore_delta = abs(_circular_delta(wind_dir, onshore_from) or 0.0) if wind_dir is not None and onshore_from is not None else None
    sea_breeze = (
        "ONSHORE_ALIGNED" if onshore_delta is not None and onshore_delta <= 45.0
        else "NOT_ONSHORE_ALIGNED" if onshore_delta is not None
        else "UNAVAILABLE_NO_CITY_WIND_BEARING"
    )
    wind_speed = fnum(latest.get("wind_knots"))
    wind_gust = fnum(latest.get("wind_gust_knots"))
    wind = {
        "status": "ok" if wind_dir is not None else "speed_only" if wind_speed is not None or wind_gust is not None else "insufficient_data",
        "direction_deg": wind_dir,
        "direction_cardinal": _cardinal(wind_dir),
        "direction_change_deg": _circular_delta(wind_dir, previous_wind_dir),
        "speed_knots": wind_speed,
        "gust_knots": wind_gust,
        "sea_breeze_evidence": sea_breeze,
        "onshore_reference_from_deg": onshore_from,
    }

    shortwave = fnum(latest.get("shortwave_w_m2"))
    old_shortwave = fnum(previous.get("shortwave_w_m2"))
    shortwave_trend = (
        round((shortwave - old_shortwave) / elapsed_h, 3)
        if shortwave is not None and old_shortwave is not None and elapsed_h and elapsed_h > 0 else None
    )
    clouds = cloud_transition(previous.get("cloud"), latest.get("cloud"))
    radiation = {
        "status": "direct" if shortwave is not None else "cloud_proxy" if clouds["transition"] != "UNKNOWN" else "insufficient_data",
        "shortwave_w_m2": shortwave,
        "shortwave_trend_w_m2_per_hour": shortwave_trend,
        "cloud_transition_proxy": clouds,
        "heating_support": (
            "SUPPORTS_HEATING" if (shortwave is not None and shortwave >= 500) or clouds["transition"] == "CLOUDS_CLEARING"
            else "SUPPORTS_CEILING" if (shortwave is not None and shortwave <= 150) or clouds["transition"] == "CLOUDS_BUILDING"
            else "NEUTRAL_OR_UNKNOWN"
        ),
    }

    dewpoint = fnum(latest.get("dewpoint_c"))
    humidity = fnum(latest.get("relative_humidity_pct"))
    temperature_c = fnum(latest.get("temperature_c"))
    depression = round(temperature_c - dewpoint, 3) if temperature_c is not None and dewpoint is not None else None
    moisture = {
        "status": "ok" if dewpoint is not None or humidity is not None else "insufficient_data",
        "dewpoint_c": dewpoint,
        "relative_humidity_pct": humidity,
        "relative_humidity_derived": latest.get("relative_humidity_derived") is True,
        "dewpoint_depression_c": depression,
        "regime": (
            "HUMID_LIMITED_HEATING" if humidity is not None and humidity >= 75
            else "DRY_HEATING_FAVORED" if depression is not None and depression >= 10
            else "INTERMEDIATE" if humidity is not None or depression is not None
            else "UNKNOWN"
        ),
    }

    phenomena = normalize_phenomena(latest.get("phenomena"))
    precip_rate = fnum(latest.get("precip_rate_mm_h"))
    precipitation_tokens = set(phenomena).intersection({"RA", "SHRA", "TSRA", "DZ", "SN", "SHSN", "SG", "PL", "GR", "GS"})
    measured_precipitation = precip_rate is not None
    precipitation = {
        "status": "measured" if measured_precipitation else "token_only" if precipitation_tokens else "no_measured_precipitation_evidence",
        "active": bool(precipitation_tokens) or bool(precip_rate and precip_rate > 0),
        "phenomena": phenomena,
        "rate_mm_h": precip_rate,
        "accumulation_mm": fnum(latest.get("precip_accumulation_mm")),
        "intensity": (
            "HEAVY" if precip_rate is not None and precip_rate >= 7.5
            else "MODERATE" if precip_rate is not None and precip_rate >= 2.5
            else "LIGHT" if precip_rate is not None and precip_rate > 0
            else "TOKEN_ONLY" if precipitation_tokens
            else "NONE_OR_UNKNOWN"
        ),
    }

    t850 = fnum(latest.get("temperature_850hpa_c"))
    pblh = fnum(latest.get("boundary_layer_height_m"))
    surface_minus_850 = round(temperature_c - t850, 3) if temperature_c is not None and t850 is not None else None
    mixing = {
        "status": "ok" if t850 is not None or pblh is not None else "insufficient_data",
        "temperature_850hpa_c": t850,
        "surface_minus_850hpa_c": surface_minus_850,
        "boundary_layer_height_m": pblh,
        "mixing_potential": (
            "STRONG" if (surface_minus_850 is not None and surface_minus_850 >= 12) or (pblh is not None and pblh >= 1500)
            else "MODERATE" if (surface_minus_850 is not None and surface_minus_850 >= 8) or (pblh is not None and pblh >= 800)
            else "WEAK_OR_STABLE" if surface_minus_850 is not None or pblh is not None
            else "UNKNOWN"
        ),
    }

    missing = [
        name for name, block in (
            ("wind_direction", wind), ("radiation", radiation), ("moisture", moisture),
            ("precipitation", precipitation), ("temperature_850hpa_or_pbl", mixing),
        ) if block["status"] in {"insufficient_data", "no_measured_precipitation_evidence"}
    ]
    if wind["status"] == "speed_only" and "wind_direction" not in missing:
        missing.append("wind_direction")
    if precipitation["status"] == "token_only":
        missing.append("precipitation_intensity")
    return {
        "wind_and_sea_breeze": wind,
        "solar_and_cloud_dynamics": radiation,
        "humidity_and_dewpoint": moisture,
        "precipitation_timing": precipitation,
        "aloft_temperature_and_mixing": mixing,
        "missing_evidence": missing,
        "diagnostic_only": True,
    }


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def normalize_phenomena(values: Any) -> list[str]:
    """Normalize common METAR/WMO weather tokens without losing provenance."""
    if isinstance(values, str):
        values = values.replace(",", " ").split()
    if not isinstance(values, list):
        return []
    known = ("TSRA", "SHRA", "FZRA", "RA", "DZ", "TS", "SN", "GR", "GS")
    result: set[str] = set()
    for value in values:
        token = str(value).upper().strip()
        for code in known:
            if code in token:
                result.add(code)
    return sorted(result)


def cloud_transition(previous: str | None, current: str | None) -> dict[str, Any]:
    ranks = {"CLR": 0, "SKC": 0, "NSC": 0, "FEW": 1, "SCT": 2, "BKN": 3, "OVC": 4}
    old, new = str(previous or "").upper(), str(current or "").upper()
    if old not in ranks or new not in ranks:
        return {"transition": "UNKNOWN", "delta_rank": None, "confidence": "low"}
    delta = ranks[new] - ranks[old]
    transition = "CLOUDS_BUILDING" if delta >= 2 else "CLOUDS_CLEARING" if delta <= -2 else "STABLE"
    return {"transition": transition, "delta_rank": delta, "confidence": "medium"}


def cooling_reversal(observations: list[dict[str, Any]]) -> dict[str, Any]:
    latest = observations[-1]
    features = heating_features(observations)
    slopes = features.get("slopes_native_per_hour") or {}
    short = slopes.get("30") if slopes.get("30") is not None else slopes.get("15")
    long = slopes.get("120") if slopes.get("120") is not None else slopes.get("60")
    max_temp = max(float(row["temperature"]) for row in observations)
    cooling = max_temp - float(latest["temperature"])
    step = 1.0 if latest.get("unit") == "C" else 2.0
    cloud = cloud_transition(observations[-2].get("cloud"), latest.get("cloud"))
    phenomena = normalize_phenomena(latest.get("phenomena"))
    reasons: list[str] = []
    score = 0.0
    if short is not None and short <= 0:
        score += 1.5
        reasons.append("temperature_flat_or_falling")
    if short is not None and long is not None and short < long * 0.4:
        score += 1.0
        reasons.append("heating_decelerated")
    if cooling >= 0.5 * step:
        score += 1.6
        reasons.append("cooling_from_intraday_max")
    if cloud["transition"] == "CLOUDS_BUILDING":
        score += 0.7
        reasons.append("clouds_building")
    if set(phenomena).intersection({"RA", "SHRA", "TS", "TSRA", "DZ"}):
        score += 1.6
        reasons.append("cooling_phenomena")
    if (latest.get("wind_knots") or 0) >= 18:
        score += 0.4
        reasons.append("strong_wind")
    if latest.get("phase") in {"past_peak", "closeout", "ended"}:
        score += 1.0
        reasons.append("past_peak_phase")
    regime = "REVERSAL_CANDIDATE" if score >= 3.0 else "COOLING" if score >= 1.8 else (
        "DECELERATING" if score >= 0.8 else "HEATING"
    )
    return {
        "thermal_regime": regime,
        "reversal_score": round(score, 3),
        "cooling_from_max_native": round(cooling, 3),
        "slopes_native_per_hour": slopes,
        "cloud_transition": cloud,
        "phenomena": phenomena,
        "reason_codes": reasons,
    }


def model_revision_asof(records: list[dict[str, Any]], as_of: datetime) -> dict[str, Any]:
    """Compare model cycles available as-of, without mixing providers."""
    eligible: list[tuple[str, datetime, datetime, dict[str, Any]]] = []
    for row in records:
        cycle = parse_time(row.get("cycle_utc"))
        available = parse_time(row.get("captured_at_utc") or row.get("generated_at_utc"))
        if cycle and available and cycle <= as_of and available <= as_of:
            model = str(row.get("model") or row.get("model_name") or row.get("source") or "unknown").upper()
            eligible.append((model, cycle, available, row))

    grouped: dict[str, list[tuple[datetime, datetime, dict[str, Any]]]] = {}
    for model, cycle, available, row in eligible:
        grouped.setdefault(model, []).append((cycle, available, row))

    per_model: dict[str, dict[str, Any]] = {}
    revisions: list[float] = []
    for model, rows in sorted(grouped.items()):
        by_cycle: dict[datetime, tuple[datetime, dict[str, Any]]] = {}
        for cycle, available, row in rows:
            if cycle not in by_cycle or available > by_cycle[cycle][0]:
                by_cycle[cycle] = (available, row)
        cycles = sorted(by_cycle)
        if len(cycles) < 2:
            per_model[model] = {"status": "insufficient_cycles", "cycle_count": len(cycles)}
            continue
        previous_cycle, current_cycle = cycles[-2:]
        previous, current = by_cycle[previous_cycle][1], by_cycle[current_cycle][1]
        previous_value = _first_number(previous.get("tmax_p50_c"), previous.get("tmax_c"))
        current_value = _first_number(current.get("tmax_p50_c"), current.get("tmax_c"))
        hours = (current_cycle - previous_cycle).total_seconds() / 3600.0
        if previous_value is None or current_value is None or hours <= 0:
            per_model[model] = {"status": "invalid_values", "cycle_count": len(cycles)}
            continue
        revision = (current_value - previous_value) * 6.0 / hours
        revisions.append(revision)
        per_model[model] = {
            "status": "ok",
            "revision_c_per_6h": round(revision, 4),
            "previous_cycle_utc": _iso(previous_cycle),
            "current_cycle_utc": _iso(current_cycle),
            "current_available_at_utc": _iso(by_cycle[current_cycle][0]),
            "cycle_count": len(cycles),
        }

    if not revisions:
        return {
            "status": "insufficient_cycles",
            "revision_c_per_6h": None,
            "cycle_count": len({cycle for _, cycle, _, _ in eligible}),
            "per_model": per_model,
        }
    result = {
        "status": "ok",
        "revision_c_per_6h": round(statistics.median(revisions), 4),
        "model_count": len(revisions),
        "per_model": per_model,
    }
    if len(revisions) == 1:
        only = next(value for value in per_model.values() if value.get("status") == "ok")
        result.update({key: value for key, value in only.items() if key.endswith("_utc")})
        result["cycle_count"] = only["cycle_count"]
    return result


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def iter_jsonl_tail(path: Path, max_bytes: int) -> Iterable[dict[str, Any]]:
    """Yield complete JSON objects from a bounded tail of an append-only log."""
    if not path.exists() or max_bytes <= 0:
        return
    size = path.stat().st_size
    offset = max(0, size - max_bytes)
    with path.open("rb") as handle:
        handle.seek(offset)
        if offset:
            handle.readline()  # The first record may start before the bounded window.
        for raw_line in handle:
            try:
                row = json.loads(raw_line.decode("utf-8", errors="replace"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(row, dict):
                yield row


def load_calibration_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def passport_prior(rows: list[dict[str, Any]], target_date: date) -> dict[str, Any]:
    """Build a causal city prior from dates strictly before target_date."""
    historical = [row for row in rows if (_date(row.get("local_date")) or target_date) < target_date]
    same_month = [row for row in historical if (_date(row.get("local_date")) or target_date).month == target_date.month]
    selected = same_month if len(same_month) >= MIN_PASSPORT_HISTORY else historical
    return {
        "status": "ok" if len(selected) >= MIN_PASSPORT_HISTORY else "insufficient_history",
        "sample_size": len(selected),
        "training_scope": "same_month" if selected is same_month else "all_prior_dates",
        "median_forecast_error_c": _median(fnum(row.get("forecast_error_c")) for row in selected),
        "median_peak_hour_local": _median(
            float(str(row.get("anchor_peak_hour_local") or "").split(":")[0])
            if str(row.get("anchor_peak_hour_local") or "").split(":")[0].isdigit() else None
            for row in selected
        ),
        "median_cloud_cover_pct": _median(fnum(row.get("avg_cloud_cover_pct")) for row in selected),
        "median_wind_speed_kmh": _median(fnum(row.get("avg_wind_speed_kmh")) for row in selected),
        "latest_training_date": max((row.get("local_date") for row in selected), default=None),
    }


def walk_forward_passport(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted((row for row in rows if _date(row.get("local_date"))), key=lambda row: row["local_date"])
    baseline_errors: list[float] = []
    corrected_errors: list[float] = []
    evaluated = 0
    for row in ordered:
        target = _date(row.get("local_date"))
        actual, anchor = fnum(row.get("actual_wu_tmax_c")), fnum(row.get("anchor_tmax_c"))
        if not target or actual is None or anchor is None:
            continue
        prior = passport_prior(ordered, target)
        bias = prior.get("median_forecast_error_c")
        if prior["status"] != "ok" or bias is None:
            continue
        baseline_errors.append(abs(actual - anchor))
        corrected_errors.append(abs(actual - (anchor + bias)))
        evaluated += 1
    reliability = "high" if evaluated >= 100 else "medium" if evaluated >= 30 else "low"
    return {
        "evaluated_days": evaluated,
        "reliability": reliability,
        "baseline_mae_c": round(statistics.mean(baseline_errors), 4) if baseline_errors else None,
        "passport_corrected_mae_c": round(statistics.mean(corrected_errors), 4) if corrected_errors else None,
        "improvement_c": round(statistics.mean(baseline_errors) - statistics.mean(corrected_errors), 4)
        if baseline_errors else None,
    }


def heating_passport_prior(
    episodes: list[dict[str, Any]],
    *,
    station: str,
    target_date: date,
    as_of: datetime,
    reached_temperature: float,
    unit: str,
    phase: str | None,
) -> dict[str, Any]:
    """Estimate remaining gain from finalized episodes available before as_of.

    The final maximum of the target day is never eligible.  Both the market
    date and the timestamp at which the outcome became available must precede
    the decision timestamp.
    """
    eligible: list[dict[str, Any]] = []
    for row in episodes:
        row_date = _date(row.get("market_date"))
        available = parse_time(row.get("outcome_available_at_utc"))
        reached = fnum(row.get("reached_temperature"))
        if (
            str(row.get("station") or "") != station
            or str(row.get("unit") or "").upper() != unit.upper()
            or row_date is None
            or row_date >= target_date
            or available is None
            or available > as_of
            or reached is None
            or abs(reached - reached_temperature) > 0.01
        ):
            continue
        eligible.append(row)

    same_month_phase = [
        row for row in eligible
        if (_date(row.get("market_date")) or target_date).month == target_date.month
        and str(row.get("reached_phase") or "") == str(phase or "")
    ]
    same_phase = [row for row in eligible if str(row.get("reached_phase") or "") == str(phase or "")]
    if len(same_month_phase) >= MIN_HEATING_EPISODES:
        selected, scope = same_month_phase, "same_month_and_phase"
    elif len(same_phase) >= MIN_HEATING_EPISODES:
        selected, scope = same_phase, "same_phase"
    else:
        selected, scope = eligible, "same_reached_temperature"

    remaining = [fnum(row.get("remaining_gain")) for row in selected]
    clean = [value for value in remaining if value is not None and value >= 0]
    return {
        "status": "ok" if len(clean) >= MIN_HEATING_EPISODES else "insufficient_history",
        "sample_size": len(clean),
        "training_scope": scope,
        "reached_temperature": reached_temperature,
        "median_remaining_gain": _median(clean),
        "probability_plus_1": round(sum(value >= (1.0 if unit.upper() == "C" else 2.0) for value in clean) / len(clean), 4)
        if clean else None,
        "probability_plus_2": round(sum(value >= (2.0 if unit.upper() == "C" else 4.0) for value in clean) / len(clean), 4)
        if clean else None,
        "latest_training_date": max((row.get("market_date") for row in selected), default=None),
        "causal_guard": "market_date_before_target_and_outcome_available_before_as_of",
    }


def heating_crossing_event(
    station: str,
    market_date: str,
    previous: dict[str, Any],
    current: dict[str, Any],
) -> dict[str, Any] | None:
    """Create a prospective event when a new whole-degree maximum is reached."""
    old_max, new_max = fnum(previous.get("observed_max")), fnum(current.get("observed_max"))
    if old_max is None or new_max is None or new_max <= old_max:
        return None
    step = 1.0 if current.get("unit") == "C" else 2.0
    reached = (new_max // step) * step
    if reached <= old_max + 1e-9:
        return None
    return {
        **SAFETY,
        "event_id": f"{station}|{market_date}|{reached:g}|{current['at'].isoformat()}",
        "station": station,
        "market_date": market_date,
        "reached_at_utc": current["at"].isoformat(),
        "reached_temperature": reached,
        "unit": current.get("unit"),
        "reached_phase": current.get("phase"),
        "cloud": current.get("cloud"),
        "wind_knots": current.get("wind_knots"),
        "phenomena": normalize_phenomena(current.get("phenomena")),
        "status": "OPEN_AWAITING_COMPLETED_DAY",
        "final_max": None,
        "remaining_gain": None,
        "diagnostic_only": True,
    }


def passport_summary(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    valid = {key: value for key, value in results.items() if value.get("improvement_c") is not None}
    reliable = {key: value for key, value in valid.items() if value.get("reliability") in {"medium", "high"}}
    improvements = [float(value["improvement_c"]) for value in reliable.values()]
    return {
        "city_count": len(results),
        "evaluated_city_count": len(valid),
        "reliable_city_count": len(reliable),
        "reliable_improved_count": sum(value > 0 for value in improvements),
        "reliable_worsened_count": sum(value < 0 for value in improvements),
        "reliable_median_improvement_c": round(statistics.median(improvements), 4) if improvements else None,
        "warning": "low_reliability_city_results_are_not_strategy_evidence",
    }


def render_markdown(payload: dict[str, Any]) -> str:
    summary = payload["city_forecast_bias_summary"]
    return "\n".join([
        "# Weather Dynamics Research",
        "",
        "Research only. No Telegram, order, live, or strategy-state influence.",
        "",
        "## Current evidence",
        "",
        f"- Dynamic snapshots: {payload['snapshot_count']}",
        f"- City forecast-bias calibrations evaluated: {summary['evaluated_city_count']} / {summary['city_count']}",
        f"- Reliable forecast-bias calibrations: {summary['reliable_city_count']}",
        f"- Reliable improved / worsened: {summary['reliable_improved_count']} / {summary['reliable_worsened_count']}",
        f"- Reliable median MAE improvement: {summary['reliable_median_improvement_c']} C",
        f"- Finalized heating-passport episodes: {payload['heating_passport_episode_count']}",
        f"- New prospective heating crossings: {payload['new_heating_crossing_count']}",
        f"- Physical-variable diagnostics: {payload['physical_diagnostic_count']}",
        "",
        "## Interpretation",
        "",
        "- City forecast bias is tested walk-forward using only earlier dates.",
        "- City heating passport uses only finalized prior-day episodes whose outcomes were already available.",
        "- Model revision uses only cycles available before the decision timestamp.",
        "- Wind, radiation, moisture, precipitation and 850 hPa/mixing remain diagnostics with explicit missing-data states.",
        "- Sea-breeze classification requires a city-specific onshore wind bearing; it is never guessed from city name.",
        "- Cloud transition and cooling reversal remain prospective until immutable hourly history accumulates.",
        "- Low-sample city results are diagnostics, not evidence for trading.",
        "",
    ])


def build_snapshots(
    book_paths: Iterable[Path],
    model_rows: list[dict[str, Any]],
    heating_episodes: list[dict[str, Any]] | None = None,
    *,
    book_tail_bytes: int = DEFAULT_BOOK_TAIL_MB * 1024 * 1024,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    histories: dict[tuple[str, str], deque[dict[str, Any]]] = defaultdict(
        lambda: deque(maxlen=MAX_OBSERVATIONS_PER_MARKET)
    )
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    model_index: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in model_rows:
        model_index[(str(row.get("icao") or row.get("station") or ""), str(row.get("local_date") or ""))].append(row)
    seen: set[tuple[str, str, str]] = set()
    calibration_cache: dict[str, list[dict[str, Any]]] = {}
    crossings: list[dict[str, Any]] = []
    heating_episodes = heating_episodes or []
    for path in book_paths:
        for row in iter_jsonl_tail(path, book_tail_bytes):
            station, market_date, observation_id = snapshot_key(row)
            identity = (station, market_date, observation_id)
            observation = observation_from_row(row)
            if not station or not market_date or not observation or identity in seen:
                continue
            observation = enrich_observation(observation, row)
            seen.add(identity)
            key = (station, market_date)
            histories[key].append(observation)
            ordered_history = sorted(histories[key], key=lambda item: item["at"])
            histories[key] = deque(ordered_history, maxlen=MAX_OBSERVATIONS_PER_MARKET)
            if len(histories[key]) < 2:
                continue
            crossing = heating_crossing_event(station, market_date, histories[key][-2], histories[key][-1])
            if crossing:
                crossings.append(crossing)
            current = histories[key][-1]
            target_date = _date(market_date)
            if station not in calibration_cache:
                calibration_cache[station] = load_calibration_rows(
                    CALIBRATION_DIR / f"{station}_forecast_error_memory.csv"
                )
            calibration = calibration_cache[station]
            latest[key] = {
                **SAFETY,
                "schema_version": SCHEMA_VERSION,
                "snapshot_id": f"{station}|{market_date}|{current['at'].isoformat()}",
                "station": station,
                "city": row.get("city"),
                "market_date": market_date,
                "as_of_utc": current["at"].isoformat(),
                "city_forecast_bias_calibration": passport_prior(calibration, target_date)
                if target_date else {"status": "invalid_date"},
                "city_heating_passport": heating_passport_prior(
                    heating_episodes,
                    station=station,
                    target_date=target_date,
                    as_of=current["at"],
                    reached_temperature=float(current.get("observed_max") or current["temperature"]),
                    unit=current["unit"],
                    phase=current.get("phase"),
                ) if target_date else {"status": "invalid_date"},
                "model_revision_momentum": model_revision_asof(model_index[key], current["at"]),
                "cloud_transition": cloud_transition(histories[key][-2].get("cloud"), current.get("cloud")),
                "cooling_reversal": cooling_reversal(list(histories[key])),
                "physical_dynamics": physical_dynamics(list(histories[key])),
                "diagnostic_only": True,
            }
    return (
        sorted(latest.values(), key=lambda row: row["as_of_utc"], reverse=True),
        sorted({row["event_id"]: row for row in crossings}.values(), key=lambda row: row["reached_at_utc"]),
    )


def append_unique(path: Path, rows: list[dict[str, Any]]) -> int:
    known = {str(row.get("snapshot_id")) for row in load_jsonl(path)}
    new = [row for row in rows if row["snapshot_id"] not in known]
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in new:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--books", nargs="*", type=Path)
    parser.add_argument("--model-history", type=Path, default=HERBIE_HISTORY)
    parser.add_argument("--heating-episodes", type=Path, default=FINALIZED_HEATING_EPISODES)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument(
        "--book-tail-mb", type=int, default=DEFAULT_BOOK_TAIL_MB,
        help="Maximum MiB read from the end of each large ladder-book journal.",
    )
    args = parser.parse_args()
    paths = args.books or sorted(BOOK_DIR.glob("books_*.jsonl"))[-3:]
    model_rows = load_jsonl(args.model_history)
    heating_episodes = load_jsonl(args.heating_episodes)
    snapshots, crossings = build_snapshots(
        paths, model_rows, heating_episodes,
        book_tail_bytes=max(1, args.book_tail_mb) * 1024 * 1024,
    )
    passport_tests: dict[str, Any] = {}
    for path in sorted(CALIBRATION_DIR.glob("*_forecast_error_memory.csv")):
        passport_tests[path.name.split("_", 1)[0]] = walk_forward_passport(load_calibration_rows(path))
    payload = {
        **SAFETY,
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "city_forecast_bias_walk_forward": passport_tests,
        "city_forecast_bias_summary": passport_summary(passport_tests),
        "heating_passport_episode_count": len(heating_episodes),
        "new_heating_crossing_count": len(crossings),
        "new_heating_crossings": crossings,
        "physical_diagnostic_count": sum("physical_dynamics" in row for row in snapshots),
        "book_input": {
            "files": [str(path) for path in paths],
            "tail_mb_per_file": max(1, args.book_tail_mb),
            "bounded_streaming": True,
        },
        "limitations": [
            "cloud_transition_is_prospective_until_immutable_hourly_history_accumulates",
            "heating_passport_requires_finalized_prior_day_episode_history",
            "model_revision_uses_only_cycles_available_by_as_of_utc",
            "optional_physical_fields_are_never_imputed_when_source_evidence_is_missing",
            "sea_breeze_requires_explicit_city_onshore_wind_bearing_metadata",
            "physical_diagnostics_are_research_only_and_not_strategy_scores",
            "no_result_may_influence_telegram_orders_or_working_strategy_state",
        ],
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    atomic_json(args.out_dir / "latest.json", payload)
    (args.out_dir / "latest.md").write_text(render_markdown(payload), encoding="utf-8")
    appended = append_unique(args.out_dir / "history.jsonl", snapshots)
    crossing_appended = append_unique(args.out_dir / "heating_crossings.jsonl", [
        {**row, "snapshot_id": row["event_id"]} for row in crossings
    ])
    print(json.dumps({
        "snapshots": len(snapshots), "appended": appended,
        "heating_crossings_appended": crossing_appended, "out": str(args.out_dir)
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
