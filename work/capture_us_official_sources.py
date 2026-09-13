#!/usr/bin/env python3
"""Capture independent official US airport observations in shadow mode."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from core.airport_api_weather_fields_v1 import awc_fields, nws_fields
from core.research_airport_scope_v1 import CONTEXT_ZONES

OUT = ROOT / "outputs"
STATIONS = {
    "KATL": "America/New_York", "KMIA": "America/New_York", "KLGA": "America/New_York",
    "KORD": "America/Chicago", "KDAL": "America/Chicago", "KAUS": "America/Chicago", "KHOU": "America/Chicago",
    "KBKF": "America/Denver", "KLAX": "America/Los_Angeles", "KSEA": "America/Los_Angeles", "KSFO": "America/Los_Angeles",
}
CONTEXT_STATIONS = CONTEXT_ZONES
AWC_URL = "https://aviationweather.gov/api/data/metar"
NWS_URL = "https://api.weather.gov/stations/{station}/observations/latest"
SYNOPTIC_URL = "https://api.synopticdata.com/v2/stations/timeseries"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), timezone.utc)
        except (ValueError, OSError):
            return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def precise_metar_temperature(raw: Any) -> float | None:
    match = re.search(r"(?:^|\s)T([01])(\d{3})([01])(\d{3})(?:\s|$)", str(raw or ""))
    if not match:
        return None
    value = int(match.group(2)) / 10.0
    return -value if match.group(1) == "1" else value


def request_json(url: str, timeout: float = 12.0) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "Polymeteo-US-Source-Observer/1.0 contact=local-shadow"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def parse_awc(payload: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict):
            continue
        station = str(item.get("icaoId") or item.get("station_id") or "").upper()
        if station not in STATIONS and station not in CONTEXT_STATIONS:
            continue
        raw = item.get("rawOb") or item.get("raw_text")
        precise = precise_metar_temperature(raw)
        candidate = {
            "source": "aviationweather_metar",
            "observation_utc": item.get("obsTime") or item.get("reportTime") or item.get("observation_time"),
            "temp_c": precise if precise is not None else fnum(item.get("temp")),
            "temp_precision": "metar_t_group_0.1c" if precise is not None else "decoded_metar",
            "raw_observation": raw,
            **awc_fields(item),
        }
        current_time = parse_time((out.get(station) or {}).get("observation_utc"))
        candidate_time = parse_time(candidate.get("observation_utc"))
        if station not in out or (candidate_time and (not current_time or candidate_time > current_time)):
            out[station] = candidate
    return out


def parse_nws(station: str, payload: Any) -> dict[str, Any]:
    properties = payload.get("properties") if isinstance(payload, dict) and isinstance(payload.get("properties"), dict) else {}
    temperature = properties.get("temperature") if isinstance(properties.get("temperature"), dict) else {}
    return {
        "source": "nws_madis_latest",
        "observation_utc": properties.get("timestamp"),
        "temp_c": fnum(temperature.get("value")),
        "temp_precision": "nws_decoded",
        "raw_observation": properties.get("rawMessage") or properties.get("textDescription"),
        **nws_fields(properties),
    }


def parse_synoptic(payload: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    rows = payload.get("STATION") if isinstance(payload, dict) else None
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        station = str(item.get("STID") or "").upper()
        observations = item.get("OBSERVATIONS") if isinstance(item.get("OBSERVATIONS"), dict) else {}
        times = observations.get("date_time") if isinstance(observations.get("date_time"), list) else []
        temperature_keys = sorted(
            key for key in observations
            if key.startswith("air_temp_set_") and not key.endswith("_qc")
        )
        candidates = []
        for index, raw_time in enumerate(times):
            observed = parse_time(raw_time)
            if observed is None:
                continue
            for key in temperature_keys:
                series = observations.get(key)
                value = fnum(series[index]) if isinstance(series, list) and index < len(series) else None
                if value is not None:
                    candidates.append((observed, value, key))
                    break
        if station in STATIONS and candidates:
            observed, value, sensor = max(candidates, key=lambda row: row[0])
            out[station] = {
                "source": "synoptic_timeseries",
                "observation_utc": observed.isoformat(),
                "temp_c": value,
                "temp_precision": "synoptic_native",
                "sensor_key": sensor,
            }
    return out


def fetch_synoptic(stations: list[str], token: str, timeout: float) -> dict[str, dict[str, Any]]:
    if not token:
        return {}
    query = urllib.parse.urlencode({
        "stid": ",".join(stations),
        "recent": 120,
        "vars": "air_temp",
        "units": "temp|C",
        "obtimezone": "utc",
        "complete": 1,
        "token": token,
    })
    return parse_synoptic(request_json(f"{SYNOPTIC_URL}?{query}", timeout))


def fetch_sources(stations: list[str], timeout: float, synoptic_token: str = "") -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    errors: dict[str, str] = {}
    awc: dict[str, dict[str, Any]] = {}
    try:
        query = urllib.parse.urlencode({"ids": ",".join(sorted(set(stations) | set(CONTEXT_STATIONS))), "format": "json", "hours": 2})
        awc = parse_awc(request_json(f"{AWC_URL}?{query}", timeout))
        received_at = now_utc()
        for station, row in awc.items():
            if station in CONTEXT_STATIONS:
                row["received_at_utc"] = received_at
    except Exception as exc:
        errors["aviationweather"] = f"{type(exc).__name__}: {exc}"
    nws: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(request_json, NWS_URL.format(station=station), timeout): station for station in stations}
        for future in as_completed(futures):
            station = futures[future]
            try:
                nws[station] = parse_nws(station, future.result())
            except Exception as exc:
                errors[f"nws:{station}"] = f"{type(exc).__name__}: {exc}"
    synoptic: dict[str, dict[str, Any]] = {}
    if synoptic_token:
        try:
            synoptic = fetch_synoptic(stations, synoptic_token, timeout)
        except Exception as exc:
            errors["synoptic"] = f"{type(exc).__name__}: {exc}"
    else:
        errors["synoptic"] = "missing_token"
    return {
        station: {"awc": awc.get(station), "nws": nws.get(station), "synoptic": synoptic.get(station)}
        for station in stations
    } | {"_airport_context": {station: awc[station] for station in CONTEXT_STATIONS if station in awc}}, errors


def source_age_minutes(source: dict[str, Any] | None, captured: datetime) -> float | None:
    observed = parse_time((source or {}).get("observation_utc"))
    return None if not observed else round((captured - observed).total_seconds() / 60.0, 3)


def source_observation_id(station: str, source: dict[str, Any] | None) -> str | None:
    """Return a stable identity for one exact source observation.

    The station-day maximum must never borrow the receipt clock of a different
    observation.  Provider, station, observation time and precise temperature
    are therefore part of the identity.  Raw text is deliberately excluded so
    harmless decoder formatting changes cannot create a second observation.
    """

    if not isinstance(source, dict):
        return None
    observed = parse_time(source.get("observation_utc"))
    temperature = fnum(source.get("temp_c"))
    provider = str(source.get("source") or "").strip()
    if observed is None or temperature is None or not provider:
        return None
    payload = "|".join(
        (
            station.upper(),
            provider,
            observed.isoformat(),
            format(temperature, ".6f"),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def observation_in_day(value, station, day, captured):
    observed = parse_time(value)
    return bool(observed is not None and observed.tzinfo is not None
                and observed <= captured
                and observed.astimezone(ZoneInfo(STATIONS[station])).date().isoformat() == day)


def build_snapshot(raw: dict[str, dict[str, Any]], captured_at: str, state: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    captured = parse_time(captured_at) or datetime.now(timezone.utc)
    rows = []
    station_state = state.get("stations") if isinstance(state.get("stations"), dict) else {}
    for station, sources in raw.items():
        awc, nws, synoptic = sources.get("awc"), sources.get("nws"), sources.get("synoptic")
        awc_age, nws_age = source_age_minutes(awc, captured), source_age_minutes(nws, captured)
        synoptic_age = source_age_minutes(synoptic, captured)
        awc_temp, nws_temp = fnum((awc or {}).get("temp_c")), fnum((nws or {}).get("temp_c"))
        synoptic_temp = fnum((synoptic or {}).get("temp_c"))
        candidates = [(awc_age, awc_temp, awc), (nws_age, nws_temp, nws)]
        candidates = [item for item in candidates if item[0] is not None and item[1] is not None and -5 <= item[0] <= 30]
        freshest = min(candidates, key=lambda item: item[0]) if candidates else (None, None, None)
        local_date = captured.astimezone(ZoneInfo(STATIONS[station])).date().isoformat()
        prior = station_state.get(station) if isinstance(station_state.get(station), dict) else {}
        same_day = (prior.get("local_date") == local_date
                    and observation_in_day(prior.get("day_max_observation_utc"), station, local_date, captured))
        rejected_prior = prior if prior.get("day_max_c") is not None and not same_day else None
        prior_day_max = fnum(prior.get("day_max_c")) if same_day else None
        day_max = prior_day_max
        day_max_observation_utc = prior.get("day_max_observation_utc") if same_day else None
        day_max_first_seen_at_utc = prior.get("day_max_first_seen_at_utc") if same_day else None
        day_max_source_observation_id = prior.get("day_max_source_observation_id") if same_day else None
        day_max_source = prior.get("day_max_source") if same_day else None
        day_max_source_temp_c = fnum(prior.get("day_max_source_temp_c")) if same_day else None
        day_max_first_seen_status = prior.get("day_max_first_seen_status") if same_day else None
        freshest_source_row = freshest[2] if isinstance(freshest[2], dict) else None
        freshest_observation_id = source_observation_id(station, freshest_source_row)
        freshest_observed = parse_time((freshest_source_row or {}).get("observation_utc"))
        advances_max = bool(
            freshest[1] is not None
            and (prior_day_max is None or freshest[1] > prior_day_max + 1e-9)
        )
        exact_equal_without_identity = bool(
            freshest[1] is not None
            and prior_day_max is not None
            and abs(freshest[1] - prior_day_max) <= 1e-9
            and not day_max_source_observation_id
        )
        if (advances_max or exact_equal_without_identity) and observation_in_day(
                (freshest_source_row or {}).get("observation_utc"), station, local_date, captured):
            day_max = freshest[1]
            day_max_observation_utc = (
                freshest_observed.isoformat() if freshest_observed else None
            )
            day_max_first_seen_at_utc = captured_at
            day_max_source_observation_id = freshest_observation_id
            day_max_source = (freshest_source_row or {}).get("source")
            day_max_source_temp_c = freshest[1]
            day_max_first_seen_status = (
                "PROVEN"
                if freshest_observed is not None
                and freshest_observed <= captured
                and freshest_observation_id
                else "NO_EVIDENCE"
            )
        synoptic_day_max = fnum(prior.get("synoptic_day_max_c")) if (prior.get("local_date") == local_date and observation_in_day(prior.get("synoptic_day_max_observation_utc"), station, local_date, captured)) else None
        synoptic_max_time = prior.get("synoptic_day_max_observation_utc") if synoptic_day_max is not None else None
        if synoptic_temp is not None and synoptic_age is not None and 0 <= synoptic_age <= 30 and observation_in_day((synoptic or {}).get("observation_utc"), station, local_date, captured):
            if synoptic_day_max is None or synoptic_temp > synoptic_day_max:
                synoptic_max_time = parse_time(synoptic["observation_utc"]).isoformat()
            synoptic_day_max = synoptic_temp if synoptic_day_max is None else max(synoptic_day_max, synoptic_temp)
        delta = None if awc_temp is None or nws_temp is None else round(awc_temp - nws_temp, 3)
        awc_time, nws_time = parse_time((awc or {}).get("observation_utc")), parse_time((nws or {}).get("observation_utc"))
        observation_gap = None if not awc_time or not nws_time else abs((awc_time - nws_time).total_seconds()) / 60.0
        agreement = delta is not None and abs(delta) <= 0.6 and observation_gap is not None and observation_gap <= 15
        awc_current = awc_age is not None and -5 <= awc_age <= 75
        nws_current = nws_age is not None and -5 <= nws_age <= 30
        if agreement and awc_current and nws_current:
            source_grade = "A"
        elif awc_current and nws_current:
            source_grade = "B"
        elif awc_current or nws_current:
            source_grade = "C"
        else:
            source_grade = "D"
        synoptic_deltas = {
            "awc_c": None if synoptic_temp is None or awc_temp is None else round(synoptic_temp - awc_temp, 3),
            "nws_c": None if synoptic_temp is None or nws_temp is None else round(synoptic_temp - nws_temp, 3),
        }
        synoptic_current = synoptic_age is not None and -5 <= synoptic_age <= 30
        comparable_deltas = [abs(value) for value in synoptic_deltas.values() if value is not None]
        synoptic_agreement = bool(synoptic_current and comparable_deltas and min(comparable_deltas) <= 0.6)
        row = {
            "schema_version": "us_official_source_snapshot_v3",
            "captured_at_utc": captured_at,
            "station": station,
            "local_date": local_date,
            "awc": None if not awc else {**awc, "age_minutes": awc_age},
            "nws": None if not nws else {**nws, "age_minutes": nws_age},
            "synoptic": None if not synoptic else {**synoptic, "age_minutes": synoptic_age},
            "freshest_temp_c": freshest[1],
            "freshest_source": (freshest[2] or {}).get("source"),
            "day_max_c": day_max,
            "day_max_observation_utc": day_max_observation_utc,
            "day_max_first_seen_at_utc": day_max_first_seen_at_utc,
            "day_max_source_observation_id": day_max_source_observation_id,
            "day_max_source": day_max_source,
            "day_max_source_temp_c": day_max_source_temp_c,
            "day_max_first_seen_status": day_max_first_seen_status or "NO_EVIDENCE",
            "synoptic_day_max_c": synoptic_day_max,
            "synoptic_day_max_observation_utc": synoptic_max_time,
            "rejected_prior_day_max": {k: rejected_prior.get(k) for k in ("local_date", "day_max_c", "day_max_observation_utc")} if rejected_prior else None,
            "source_delta_c": delta,
            "synoptic_delta_c": synoptic_deltas,
            "synoptic_agreement": synoptic_agreement,
            "synoptic_observation_ready": synoptic_current,
            "synoptic_decision_influence": False,
            "observation_gap_minutes": None if observation_gap is None else round(observation_gap, 3),
            "source_agreement": agreement,
            "observation_ready": bool(awc_current or nws_current),
            "source_grade": source_grade,
            "verification_ready": bool(agreement and awc_current and nws_current),
        }
        rows.append(row)
        station_state[station] = {
            "local_date": local_date,
            "day_max_c": day_max,
            "day_max_observation_utc": day_max_observation_utc,
            "day_max_first_seen_at_utc": day_max_first_seen_at_utc,
            "day_max_source_observation_id": day_max_source_observation_id,
            "day_max_source": day_max_source,
            "day_max_source_temp_c": day_max_source_temp_c,
            "day_max_first_seen_status": day_max_first_seen_status or "NO_EVIDENCE",
            "synoptic_day_max_c": synoptic_day_max,
            "synoptic_day_max_observation_utc": synoptic_max_time,
            "rejected_prior_day_max": {k: rejected_prior.get(k) for k in ("local_date", "day_max_c", "day_max_observation_utc")} if rejected_prior else None,
            "updated_at_utc": captured_at,
        }
    return rows, {"schema_version": 2, "updated_at_utc": captured_at, "stations": station_state}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def append_changed(path: Path, rows: list[dict[str, Any]], state: dict[str, Any]) -> None:
    signatures = state.get("signatures") if isinstance(state.get("signatures"), dict) else {}
    changed = []
    for row in rows:
        signature = json.dumps({key: row.get(key) for key in ("local_date", "freshest_temp_c", "day_max_c", "day_max_observation_utc", "day_max_first_seen_at_utc", "day_max_source_observation_id", "day_max_source", "day_max_source_temp_c", "day_max_first_seen_status", "source_delta_c", "verification_ready", "awc", "nws", "synoptic", "synoptic_day_max_c", "synoptic_agreement")}, sort_keys=True)
        if signatures.get(row["station"]) != signature:
            changed.append(row)
        signatures[row["station"]] = signature
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in changed:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    state["signatures"] = signatures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--timeout", type=float, default=12.0)
    parser.add_argument("--station", action="append", dest="stations")
    args = parser.parse_args()
    stations = sorted({value.upper() for value in (args.stations or STATIONS) if value.upper() in STATIONS})
    captured_at = now_utc()
    raw, errors = fetch_sources(stations, args.timeout, os.environ.get("SYNOPTIC_API_TOKEN", "").strip())
    context_received = now_utc()
    previous_context = read_json(args.outputs / "airport_context_receipts_v1.json")
    # A temporary failed response must not erase first-receipt evidence.
    next_context = {s: r for s, r in previous_context.items() if s in CONTEXT_STATIONS and isinstance(r, dict)}
    context_rows = []
    for station, row in raw.pop("_airport_context", {}).items():
        observed = parse_time(row.get("observation_utc"))
        if observed is not None:
            # Retain the first receipt of this exact raw report across repolls.
            identity = hashlib.sha256(str(row.get("raw_observation") or "").encode()).hexdigest()
            received = row.get("received_at_utc") or context_received
            previous = previous_context.get(station) or {}
            prior_time = parse_time(previous.get("received_at_utc"))
            if previous.get("identity") == identity and prior_time and observed <= prior_time <= parse_time(received):
                received = previous["received_at_utc"]
            envelope = dict(station=station, local_date=observed.astimezone(ZoneInfo(CONTEXT_STATIONS[station])).date().isoformat(),
                airport_context=dict(row, station=station, temperature_c=row.get("temp_c"), observation_utc=observed.isoformat(), received_at_utc=received),
                decision_influence=False, context_only=True, fetch_status="received")
            next_context[station] = dict(identity=identity, received_at_utc=received, envelope=envelope)
            context_rows.append(envelope)
    present = {r["station"] for r in context_rows}
    for station, saved in next_context.items():
        envelope = saved.get("envelope") or {}
        observed = parse_time((envelope.get("airport_context") or {}).get("observation_utc"))
        if station not in present and envelope.get("station") == station and observed and 0 <= (parse_time(context_received) - observed).total_seconds() <= 7200:
            context_rows.append(dict(envelope, fetch_status="retained_after_missing_response", last_poll_at_utc=context_received))
    source_state_path = args.outputs / "us_official_source_state.json"
    state = read_json(source_state_path)
    rows, next_state = build_snapshot(raw, captured_at, state)
    history_state = read_json(args.outputs / "us_official_source_history_state.json")
    # Preserve late previous-day reports independently of the current market snapshot.
    from core.airport_observation_journal_v1 import append as append_airport_history
    try:
        context_history = append_airport_history(
            args.outputs / "airport_observation_journal_v1" / "observations.sqlite",
            context_rows, CONTEXT_STATIONS, context_received)
    except (OSError, ValueError, sqlite3.Error) as exc:
        context_history = {"status": "ERROR", "error_type": type(exc).__name__}
        errors['airport_observation_journal_v1'] = type(exc).__name__
    append_changed(args.outputs / "us_official_source_history.jsonl", rows, history_state)
    atomic(args.outputs / "us_official_source_snapshot.json", {"generated_at_utc": captured_at, "rows": rows, "context_rows": context_rows, "errors": errors, "shadow_only": True})
    atomic(args.outputs / "airport_context_receipts_v1.json", next_context)
    atomic(source_state_path, next_state)
    atomic(args.outputs / "us_official_source_history_state.json", history_state)
    summary = {"generated_at_utc": captured_at, "stations": len(rows), "awc_present": sum(bool(row.get("awc")) for row in rows), "nws_present": sum(bool(row.get("nws")) for row in rows), "synoptic_present": sum(bool(row.get("synoptic")) for row in rows), "synoptic_agreement": sum(bool(row.get("synoptic_agreement")) for row in rows), "observation_ready": sum(bool(row.get("observation_ready")) for row in rows), "verification_ready": sum(bool(row.get("verification_ready")) for row in rows), "errors": len(errors), "shadow_only": True, "synoptic_decision_influence": False}
    summary['context_history'] = context_history
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
