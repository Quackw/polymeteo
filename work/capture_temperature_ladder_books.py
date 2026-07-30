#!/usr/bin/env python3
"""Capture every active temperature ladder token from the canonical quote cache."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs" / "temperature_ladder_books"
DEFAULT_CACHE = Path("/Users/mac/Projects/polymeteo/data/polymarket_connection_quote_cache.json")
MODEL_DIR = ROOT / "outputs" / "models"
HERBIE_FUSION = ROOT / "outputs" / "weather_herbie_live_fusion.csv"
DAY_STATE = Path(os.environ.get("WEATHER_DAY_STATE_PATH", ROOT / "outputs" / "weather_day_state_full_shadow.json"))
US_OFFICIAL_SNAPSHOT = ROOT / "outputs" / "us_official_source_snapshot.json"
US_GUIDANCE_SNAPSHOTS = {
    "hrrr": ROOT / "outputs" / "us_hrrr_shadow_snapshot.json",
    "nbm": ROOT / "outputs" / "us_nbm_shadow_snapshot.json",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def first_number(*values: Any) -> float | None:
    for value in values:
        number = fnum(value)
        if number is not None:
            return number
    return None


def wind_direction_degrees(value: Any, speed_knots: Any = None) -> float | None:
    """Normalize METAR wind direction without turning VRB or calm into north."""
    text = str(value or "").strip().upper()
    if not text or text == "VRB":
        return None
    direction = fnum(value)
    if direction is None or direction < 0 or direction > 360:
        return None
    speed = fnum(speed_knots)
    if direction in {0, 360} and (speed is None or speed <= 0):
        return None
    return round(direction % 360, 3)


def c_to_market_unit(value_c: Any, unit: Any) -> float | None:
    """Preserve source precision when projecting Celsius into market units."""
    value = fnum(value_c)
    if value is None:
        return None
    converted = value * 9.0 / 5.0 + 32.0 if str(unit or "C").upper() == "F" else value
    return round(converted, 4)


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def levels(value: Any, reverse: bool = False) -> list[dict[str, float]]:
    rows = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        price, size = fnum(item.get("price")), fnum(item.get("size"))
        if price is not None and size is not None and price > 0 and size > 0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda row: row["price"], reverse=reverse)


def simulate_one_dollar(asks: list[dict[str, float]]) -> dict[str, Any]:
    remaining, shares, cost = 1.0, 0.0, 0.0
    for level in asks:
        available_cost = level["price"] * level["size"]
        used = min(remaining, available_cost)
        shares += used / level["price"]
        cost += used
        remaining -= used
        if remaining <= 1e-9:
            break
    return {"fully_filled": remaining <= 1e-9, "avg_price": round(cost / shares, 8) if shares else None, "shares": round(shares, 8), "cost_usd": round(cost, 8)}


def simulate_sell_to_bids(bids: list[dict[str, float]], shares: float) -> dict[str, Any]:
    remaining, proceeds = shares, 0.0
    for level in bids:
        used = min(remaining, level["size"])
        proceeds += used * level["price"]
        remaining -= used
        if remaining <= 1e-9: break
    sold = shares - remaining
    return {"fully_filled": remaining <= 1e-9, "shares_sold": round(sold, 8), "avg_price": round(proceeds / sold, 8) if sold else None, "proceeds_usd": round(proceeds, 8)}


def read_json_snapshot(path: Path, attempts: int = 4, delay_seconds: float = 0.1) -> Any:
    """Read a shared JSON snapshot, tolerating a writer's short truncate/write window."""
    last_error: OSError | json.JSONDecodeError | None = None
    for attempt in range(max(1, attempts)):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt + 1 < max(1, attempts):
                time.sleep(max(0.0, delay_seconds))
    assert last_error is not None
    raise last_error


def load_targets(path: Path, dates: set[str] | None = None, stations: set[str] | None = None) -> list[dict[str, Any]]:
    payload = read_json_snapshot(path)
    source = payload.get("rows", []) if isinstance(payload, dict) else []
    targets, seen = [], set()
    for row in source:
        if not isinstance(row, dict) or not row.get("active") or row.get("closed") or not row.get("accepting_orders"):
            continue
        if dates and str(row.get("local_date")) not in dates:
            continue
        if stations and str(row.get("icao") or "").upper() not in stations:
            continue
        token = str(row.get("token_id") or "")
        if not token or token in seen:
            continue
        seen.add(token)
        targets.append({key: row.get(key) for key in ("icao", "city", "city_slug", "local_date", "market_unit", "bucket_c", "bucket_label", "side", "token_id", "condition_id", "market_slug", "event_slug", "event_url", "min_tick", "order_min_size", "liquidity", "volume")})
    return targets


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists(): return []
    out=[]
    for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
        try: row=json.loads(line)
        except json.JSONDecodeError: continue
        if isinstance(row,dict): out.append(row)
    return out


def latest_model(path: Path) -> dict[tuple[str,str],dict[str,Any]]:
    out={}
    for row in read_jsonl(path):
        key=(str(row.get("icao") or "").upper(),str(row.get("local_date") or ""))
        if key[0] and key[1] and (key not in out or str(row.get("generated_at_utc") or "")>str(out[key].get("generated_at_utc") or "")): out[key]=row
    return out


def latest_herbie(path: Path) -> dict[tuple[str,str],dict[str,Any]]:
    if not path.exists(): return {}
    with path.open(encoding="utf-8",errors="replace",newline="") as h: rows=list(csv.DictReader(h))
    return {(str(r.get("station") or "").upper(),str(r.get("date") or "")):r for r in rows}


def load_day_state(path: Path) -> dict[str, dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {str(key).upper(): row for key, row in value.items() if isinstance(row, dict)} if isinstance(value, dict) else {}


def load_us_official(path: Path) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    rows = payload.get("rows") if isinstance(payload, dict) else []
    return {str(row.get("station") or "").upper(): row for row in rows if isinstance(row, dict) and row.get("station")}


def load_us_guidance(paths: dict[str, Path]) -> dict[tuple[str, str], dict[str, Any]]:
    guidance: dict[tuple[str, str], dict[str, Any]] = {}
    for model, path in paths.items():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or payload.get("decision_influence") is not False:
            continue
        for row in payload.get("rows") if isinstance(payload.get("rows"), list) else []:
            if not isinstance(row, dict) or row.get("decision_influence") is not False:
                continue
            key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
            if key[0] and key[1]:
                guidance.setdefault(key, {})[model] = row
    return guidance


def weather_snapshot(target: dict[str, Any], states: dict[str, dict[str, Any]], captured_at: str, source_utc: str | None, us_official: dict[str, dict[str, Any]] | None = None, us_guidance: dict[tuple[str, str], dict[str, Any]] | None = None) -> dict[str, Any]:
    station = str(target.get("icao") or "").upper()
    state = states.get(station, {})
    metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
    phase = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), dict) else {}
    qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
    captured, observed = parse_time(captured_at), parse_time(metar.get("obs_dt"))
    age_minutes = (
        (captured - observed).total_seconds() / 60
        if captured and observed
        else fnum(metar.get("obs_age_min"))
    )
    date_aligned = str(state.get("date") or "") == str(target.get("local_date") or "")
    fresh = bool(date_aligned and age_minutes is not None and -5 <= age_minutes <= 90)
    official = (us_official or {}).get(station)
    guidance = (us_guidance or {}).get((station, str(target.get("local_date") or "")))
    market_unit = str(target.get("market_unit") or "C").upper()
    current_c = fnum(metar.get("temp_c")) if date_aligned else None
    observed_c = fnum(state.get("day_max")) if date_aligned else None
    official_c = fnum(official.get("freshest_temp_c")) if isinstance(official, dict) else None
    # Immediately after a local-day reset the main state can briefly expose a
    # fresh current observation before day_max is initialized. A running
    # maximum can never be below a same-day current observation, so preserve
    # dimensional completeness with a monotonic floor instead of emitting a
    # missing native-F maximum.
    observed_floor = [
        value for value in (observed_c, current_c)
        if value is not None
    ]
    if (
        isinstance(official, dict)
        and str(official.get("local_date") or "") == str(target.get("local_date") or "")
        and official_c is not None
    ):
        observed_floor.append(official_c)
    observed_c = max(observed_floor) if observed_floor else None
    # A daily maximum can arrive in a SPECI between two routine METARs.  A
    # later routine report may be cooler (for example after TSRA), but it
    # cannot erase the maximum already observed for this market day.
    max_semantic_key = str(state.get("last_max_alert_semantic_key") or "")
    max_confirmation = (
        "official" if "market_confirmed_max" in max_semantic_key else None
    )
    max_time_local = (
        str(state.get("day_max_time_local") or "") if date_aligned else ""
    )
    max_observation_id = None
    if observed_c is not None and max_time_local:
        max_observation_id = (
            f"{station}|{target.get('local_date')}|{observed_c:g}|{max_time_local}"
        )
    precision = None
    if isinstance(official, dict):
        freshest = str(official.get("freshest_source") or "")
        source_row = official.get("awc") if freshest == "aviationweather_metar" else official.get("nws") if freshest == "nws_madis_latest" else None
        if isinstance(source_row, dict):
            precision = source_row.get("temp_precision")
    wind_speed = first_number(metar.get("wind_speed_knots"), metar.get("wind_speed")) if date_aligned else None
    return {
        "captured_with_book": True,
        "weather_snapshot_utc": captured_at,
        "source_snapshot_utc": source_utc,
        "date_aligned": date_aligned,
        "fresh": fresh,
        "observation_utc": metar.get("obs_dt") if date_aligned else None,
        "observation_age_minutes": round(age_minutes, 3) if age_minutes is not None else None,
        "current_temp_c": current_c,
        "observed_max_c": observed_c,
        "market_temperature_unit": market_unit,
        "current_temp_market_unit": c_to_market_unit(current_c, market_unit),
        "observed_max_market_unit": c_to_market_unit(observed_c, market_unit),
        "official_temp_c_precise": official_c,
        "official_temp_market_unit_precise": c_to_market_unit(official_c, market_unit),
        "official_temp_precision": precision,
        "temperature_conversion": {
            "source_unit": "C",
            "market_unit": market_unit,
            "formula": "C*9/5+32" if market_unit == "F" else "identity",
            "rounding": "none_before_bucket_comparison",
        },
        "observed_max_time_local": max_time_local or None,
        "observed_max_observation_id": max_observation_id,
        "observed_max_confirmation": max_confirmation,
        "observed_max_semantic_key": max_semantic_key or None,
        "day_state": phase.get("state") if date_aligned else None,
        "temperature_phase": phase.get("temperature_phase") if date_aligned else None,
        "time_of_day_phase": phase.get("time_of_day_phase") if date_aligned else None,
        "local_time": phase.get("local_time") if date_aligned else None,
        "remaining_gain_c": fnum(phase.get("remaining_gain")) if date_aligned else None,
        "closeout_mode": bool(phase.get("closeout_mode")) if date_aligned else None,
        "trading_bias": phase.get("trading_bias") if date_aligned else None,
        "phenomena": metar.get("phenomena") if date_aligned and isinstance(metar.get("phenomena"), list) else [],
        "cloud_cover_category": metar.get("cloud_cover_category") if date_aligned else None,
        "wind_speed_knots": wind_speed,
        "wind_gust_knots": first_number(metar.get("wind_gust_knots"), metar.get("wind_gust")) if date_aligned else None,
        "wind_direction_deg": wind_direction_degrees(
            metar.get("wind_direction_deg", metar.get("wind_dir")), wind_speed
        ) if date_aligned else None,
        "dewpoint_c": first_number(
            metar.get("dewpoint_c_precise"), metar.get("dewpoint_c"), metar.get("dew_point_c")
        ) if date_aligned else None,
        "source": metar.get("source") if date_aligned else None,
        "source_quality_grade": qc.get("source_quality_grade") if date_aligned else None,
        "observation_trust_score": fnum(qc.get("observation_trust_score")) if date_aligned else None,
        "source_consistency_score": fnum(qc.get("source_consistency_score")) if date_aligned else None,
        "observation_preference": qc.get("observation_preference") if date_aligned else None,
        "verification_ready": bool(qc.get("verification_ready_flag")) if date_aligned else False,
        "wu_present": bool(qc.get("wu_present")) if date_aligned else False,
        "wu_age_minutes": fnum(qc.get("wu_age_min")) if date_aligned else None,
        "wu_metar_delta_c": fnum(qc.get("wu_metar_delta")) if date_aligned else None,
        "source_conflict_flags": qc.get("source_conflict_flags") if date_aligned and isinstance(qc.get("source_conflict_flags"), list) else [],
        "stale_flags": qc.get("stale_flags") if date_aligned and isinstance(qc.get("stale_flags"), list) else [],
        "us_official_sources": official if isinstance(official, dict) and str(official.get("local_date")) == str(target.get("local_date")) else None,
        "us_model_guidance_shadow": guidance if isinstance(guidance, dict) else None,
    }


def normalized_bucket_c(target: dict[str,Any]) -> float | None:
    value=fnum(target.get("bucket_c"))
    if value is None:return None
    return round((value-32)*5/9,4) if str(target.get("market_unit") or "C").upper()=="F" else value


def bucket_interval_c(target: dict[str, Any]) -> tuple[float | None, float | None] | None:
    """Return resolution boundaries for an exact/range bucket.

    A US label such as 92 with slug 92-93f resolves for either integer
    report, so its continuous interval is [91.5F, 93.5F), not a single 1F
    bucket around 92F.
    """
    label = str(target.get("bucket_label") or "").strip().lower()
    unit = str(target.get("market_unit") or "C").upper()
    value = fnum(target.get("bucket_c"))
    if value is None:
        return None
    # Forecasts are continuous, while the market resolves to a reported whole
    # degree. Include the half-degree rounding boundary for open-ended buckets.
    half_step = 0.5 if unit == "C" else 5.0 / 18.0
    normalized = normalized_bucket_c(target)
    if normalized is None:
        return None
    lower_tail = label.startswith(("<=", "<", "≤")) or "or below" in label
    upper_tail = label.startswith((">=", ">", "≥")) or "or higher" in label
    if lower_tail:
        return None, round(normalized + half_step, 6)
    if upper_tail:
        return round(normalized - half_step, 6), None
    low_reported = high_reported = value
    if unit == "F":
        slug = str(target.get("market_slug") or "").lower()
        match = re.search(r"-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)f(?:-|$)", slug)
        if match:
            low_reported, high_reported = float(match.group(1)), float(match.group(2))
        low = (low_reported - 0.5 - 32.0) * 5.0 / 9.0
        high = (high_reported + 0.5 - 32.0) * 5.0 / 9.0
    else:
        low, high = low_reported - 0.5, high_reported + 0.5
    return round(low, 6), round(high, 6)


def bucket_interval_market_unit(target: dict[str, Any], interval_c: tuple[float | None, float | None] | None = None) -> dict[str, Any] | None:
    interval = interval_c if interval_c is not None else bucket_interval_c(target)
    if interval is None:
        return None
    unit = str(target.get("market_unit") or "C").upper()
    low, high = interval
    return {
        "low": c_to_market_unit(low, unit),
        "high": c_to_market_unit(high, unit),
        "unit": unit,
        "boundary_semantics": "low_inclusive_high_exclusive",
    }


def interval_contains(value: float, interval: tuple[float | None, float | None]) -> bool:
    low, high = interval
    return (low is None or value >= low) and (high is None or value < high)


def model_relation(tmax: float | None, strike: float | None, side: str, interval: tuple[float | None, float | None] | None = None) -> str:
    if tmax is None or strike is None:return "missing"
    supports_yes = interval_contains(tmax, interval) if interval else abs(tmax-strike)<0.5
    return "supports" if (supports_yes if side=="YES" else not supports_yes) else "against"


def exact_bucket_probability(values: list[float], strike_c: float | None, unit: str, interval: tuple[float | None, float | None] | None = None) -> dict[str, Any]:
    clean = [float(x) for x in values if x is not None]
    if len(clean) < 2 or strike_c is None:
        return {"status": "missing", "probability": None, "mean_c": None, "sigma_c": None}
    mean = sum(clean) / len(clean)
    disagreement = max(clean) - min(clean)
    sigma = max(0.75, disagreement, 0.5)
    lower = interval[0] if interval else strike_c - (0.5 if str(unit).upper() == "C" else 5.0 / 18.0)
    upper = interval[1] if interval else strike_c + (0.5 if str(unit).upper() == "C" else 5.0 / 18.0)
    half_width = (upper - lower) / 2.0 if lower is not None and upper is not None else None
    root2 = math.sqrt(2.0)
    cdf = lambda x: 0.5 * (1.0 + math.erf((x - mean) / (sigma * root2)))
    lower_cdf = 0.0 if lower is None else cdf(lower)
    upper_cdf = 1.0 if upper is None else cdf(upper)
    probability = max(0.0, min(1.0, upper_cdf - lower_cdf))
    return {"status": "shadow_proxy_uncalibrated", "probability": round(probability, 6), "mean_c": round(mean, 4), "sigma_c": round(sigma, 4), "half_width_c": None if half_width is None else round(half_width, 4), "interval_low_c": None if lower is None else round(lower, 4), "interval_high_c": None if upper is None else round(upper, 4), "model_count": len(clean)}


def cycle_age_hours(value: Any, reference: str) -> float | None:
    cycle, captured = parse_time(value), parse_time(reference)
    if not cycle or not captured:
        return None
    return round((captured - cycle).total_seconds() / 3600.0, 3)


def fresh_relation(tmax: float | None, strike: float | None, side: str, interval: tuple[float | None, float | None] | None, cycle_utc: Any, reference: str, max_age_hours: float = 18.0) -> tuple[str, float | None]:
    age = cycle_age_hours(cycle_utc, reference)
    if age is None:
        return ("missing" if tmax is None else "cycle_missing"), age
    if age < -1 or age > max_age_hours:
        return "stale", age
    return model_relation(tmax, strike, side, interval), age


def enrich_targets(targets: list[dict[str,Any]]) -> list[dict[str,Any]]:
    ifs=latest_model(MODEL_DIR/"ifs_tmax_shadow.jsonl");aifs=latest_model(MODEL_DIR/"aifs_tmax_shadow.jsonl");herbie=latest_herbie(HERBIE_FUSION)
    hm=datetime.fromtimestamp(HERBIE_FUSION.stat().st_mtime,timezone.utc).replace(microsecond=0).isoformat() if HERBIE_FUSION.exists() else None
    states=load_day_state(DAY_STATE); official=load_us_official(US_OFFICIAL_SNAPSHOT); guidance=load_us_guidance(US_GUIDANCE_SNAPSHOTS); weather_time=now_utc()
    dm=datetime.fromtimestamp(DAY_STATE.stat().st_mtime,timezone.utc).replace(microsecond=0).isoformat() if DAY_STATE.exists() else None
    out=[]
    for target in targets:
        key=(str(target.get("icao") or "").upper(),str(target.get("local_date") or ""));strike=normalized_bucket_c(target);interval=bucket_interval_c(target);side=str(target.get("side") or "").upper();i,a,h=ifs.get(key,{}),aifs.get(key,{}),herbie.get(key,{})
        iv,av,hv=fnum(i.get("tmax_c")),fnum(a.get("tmax_c")),fnum(h.get("adjusted_tmax_c"))
        probability = exact_bucket_probability([x for x in (iv, av, hv) if x is not None], strike, str(target.get("market_unit") or "C"), interval)
        ir,ia=fresh_relation(iv,strike,side,interval,i.get("cycle_utc"),weather_time); ar,aa=fresh_relation(av,strike,side,interval,a.get("cycle_utc"),weather_time); hr,ha=fresh_relation(hv,strike,side,interval,h.get("cycle_utc"),weather_time)
        interval_payload=None if not interval else {"low":interval[0],"high":interval[1]}
        native_interval = bucket_interval_market_unit(target, interval)
        features={"captured_with_book":True,"bucket_interval_c":interval_payload,"exact_bucket_probability":probability,"ifs":{"tmax_c":iv,"relation":ir,"cycle_age_hours":ia,"cycle_utc":i.get("cycle_utc"),"generated_at_utc":i.get("generated_at_utc")},"aifs":{"tmax_c":av,"relation":ar,"cycle_age_hours":aa,"cycle_utc":a.get("cycle_utc"),"generated_at_utc":a.get("generated_at_utc")},"herbie":{"adjusted_tmax_c":hv,"relation":hr,"cycle_age_hours":ha,"cycle_utc":h.get("cycle_utc"),"source_snapshot_utc":hm,"fusion_status":h.get("fusion_status")}}
        out.append({**target,"bucket_c_normalized":strike,"bucket_interval_c":interval_payload,"bucket_interval_market_unit":native_interval,"model_features":features,"weather_facts":weather_snapshot(target,states,weather_time,dm,official,guidance)})
    return out


def fetch(target: dict[str, Any], timeout: float) -> dict[str, Any]:
    token = str(target["token_id"])
    url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token, safe="")
    started = datetime.now(timezone.utc)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoLadderCapture/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        received = datetime.now(timezone.utc)
        asks, bids = levels(payload.get("asks")), levels(payload.get("bids"), reverse=True)
        fill = simulate_one_dollar(asks)
        started_text = started.replace(microsecond=0).isoformat()
        received_text = received.replace(microsecond=0).isoformat()
        return {**target, "request_started_at_utc": started_text, "received_at_utc": received_text, "captured_at_utc": received_text, "request_duration_ms": round((received - started).total_seconds() * 1000, 3), "fetch_status": "ok", "error": "", "best_ask": asks[0]["price"] if asks else None, "best_bid": bids[0]["price"] if bids else None, "spread": round(asks[0]["price"] - bids[0]["price"], 8) if asks and bids else None, "ask_depth_usd": round(sum(x["price"] * x["size"] for x in asks), 6), "bid_depth_usd": round(sum(x["price"] * x["size"] for x in bids), 6), "asks_top": asks[:10], "bids_top": bids[:10], "fill_1usd": fill, "book_timestamp": payload.get("timestamp"), "book_hash": payload.get("hash")}
    except Exception as exc:
        received = datetime.now(timezone.utc)
        started_text = started.replace(microsecond=0).isoformat()
        received_text = received.replace(microsecond=0).isoformat()
        return {**target, "request_started_at_utc": started_text, "received_at_utc": received_text, "captured_at_utc": received_text, "request_duration_ms": round((received - started).total_seconds() * 1000, 3), "fetch_status": "error", "error": f"{type(exc).__name__}: {exc}", "best_ask": None, "best_bid": None, "fill_1usd": {"fully_filled": False}}


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def compact_signature(row: dict[str, Any]) -> str:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    model_signal = []
    for model in ("herbie", "ifs", "aifs"):
        item = features.get(model) if isinstance(features.get(model), dict) else {}
        model_signal.extend([item.get("relation"), item.get("adjusted_tmax_c") if model == "herbie" else item.get("tmax_c"), item.get("cycle_utc")])
    model_signal.append(features.get("exact_bucket_probability"))
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    weather_signal = [weather.get(key) for key in ("fresh", "observation_utc", "current_temp_c", "observed_max_c", "observed_max_time_local", "observed_max_observation_id", "observed_max_confirmation", "current_temp_market_unit", "observed_max_market_unit", "official_temp_c_precise", "official_temp_market_unit_precise", "official_temp_precision", "day_state", "temperature_phase", "remaining_gain_c", "closeout_mode", "trading_bias", "phenomena", "cloud_cover_category", "wind_speed_knots", "wind_gust_knots", "wind_direction_deg", "dewpoint_c", "source_quality_grade", "observation_trust_score", "source_consistency_score", "observation_preference", "verification_ready", "wu_present", "wu_age_minutes", "wu_metar_delta_c", "source_conflict_flags", "stale_flags", "us_official_sources", "us_model_guidance_shadow")]
    # Level sizes fluctuate constantly. Price/model changes trigger an immediate
    # snapshot; the hourly heartbeat preserves unchanged full depth.
    values = [row.get("fetch_status"), row.get("best_ask"), row.get("best_bid"), fill.get("fully_filled"), fill.get("avg_price"), model_signal, weather_signal]
    return json.dumps(values, separators=(",", ":"))


def capture(cache: Path, out_dir: Path, workers: int = 12, timeout: float = 8.0, dates: set[str] | None = None, stations: set[str] | None = None) -> dict[str, Any]:
    targets = enrich_targets(load_targets(cache, dates, stations))
    rows = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(fetch, target, timeout) for target in targets]
        for future in as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda row: (str(row.get("local_date")), str(row.get("icao")), fnum(row.get("bucket_c")) or -999, str(row.get("side"))))
    date = datetime.now(timezone.utc).date().isoformat()
    state_path = out_dir / "state.json"
    state = read_state(state_path)
    previous = state.get("signatures", {}) if isinstance(state.get("signatures"), dict) else {}
    cycle = int(state.get("cycle", 0)) + 1
    heartbeat = cycle % 12 == 0
    changed = [row for row in rows if heartbeat or previous.get(str(row.get("token_id"))) != compact_signature(row)]
    append_jsonl(out_dir / f"books_{date}.jsonl", changed)
    signatures = {str(row.get("token_id")): compact_signature(row) for row in rows}
    state_path.write_text(json.dumps({"cycle": cycle, "updated_at_utc": now_utc(), "signatures": signatures}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    summary = {"schema_version": "temperature_ladder_books_v1", "captured_at_utc": now_utc(), "cache": str(cache), "targets": len(targets), "ok": sum(row["fetch_status"] == "ok" for row in rows), "errors": sum(row["fetch_status"] != "ok" for row in rows), "written": len(changed), "heartbeat": heartbeat, "cities": len({row.get("icao") for row in rows}), "events": len({row.get("event_slug") for row in rows}), "dates": sorted({str(row.get("local_date")) for row in rows}), "journal": str(out_dir / f"books_{date}.jsonl")}
    (out_dir / "status.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--station", action="append", dest="stations")
    args = parser.parse_args()
    print(json.dumps(capture(args.cache, args.out_dir, args.workers, args.timeout, set(args.dates) if args.dates else None, {x.upper() for x in args.stations} if args.stations else None), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
