#!/usr/bin/env python3
"""Fast, market-free weather-event observer for the configured stations."""

from __future__ import annotations

import argparse
import ast
import csv
import gzip
import io
import json
import math
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCHEMA = "weather_event_shadow_v1"
CACHE_URL = "https://aviationweather.gov/data/cache/metars.cache.csv.gz"
HORIZONS_MINUTES = (10, 20, 30, 60)
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}

PRECIP_TOKENS = ("RA", "DZ", "SN", "SG", "PL", "GR", "GS", "UP", "SH")
THUNDER_TOKENS = ("TS", "VCTS")
FOG_TOKENS = ("FG", "BR")
AEROSOL_TOKENS = ("FU", "DU", "SA", "HZ", "VA")
SNOW_TOKENS = ("SN", "SG", "PL", "FZRA")
STATION_SUPPLEMENTS = {
    "ZGGG": {
        "name": "Guangzhou / Baiyun 🇨🇳",
        "city": "Guangzhou",
        "lat": 23.3924,
        "lon": 113.2988,
    },
    "MPTO": {
        "name": "Panama City — Tocumen",
        "city": "Panama City",
        "lat": 9.0714,
        "lon": -79.3835,
    },
    "MPMG": {
        "name": "Panama City — Albrook",
        "city": "Panama City",
        "lat": 8.9733,
        "lon": -79.5556,
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_stations(source: Path) -> dict[str, dict[str, Any]]:
    """Read the literal station map without importing the trading program."""
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(
            isinstance(target, ast.Name) and target.id == "STATIONS"
            for target in targets
        ):
            continue
        if not isinstance(node.value, ast.Dict):
            break
        output: dict[str, dict[str, Any]] = {}
        for key_node, value_node in zip(node.value.keys, node.value.values):
            if not isinstance(value_node, ast.Dict):
                continue
            try:
                icao = str(ast.literal_eval(key_node)).upper()
            except (ValueError, TypeError):
                continue
            config: dict[str, Any] = {}
            for field_node, item_node in zip(
                value_node.keys,
                value_node.values,
            ):
                try:
                    field = str(ast.literal_eval(field_node))
                except (ValueError, TypeError):
                    continue
                if field not in {"lat", "lon", "name", "city"}:
                    continue
                try:
                    config[field] = ast.literal_eval(item_node)
                except (ValueError, TypeError):
                    continue
            if config.get("lat") is not None and config.get("lon") is not None:
                output[icao] = config
        for icao, config in STATION_SUPPLEMENTS.items():
            output.setdefault(icao, dict(config))
        return output
    raise ValueError("STATIONS literal not found")


def parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def number(value: Any) -> float | None:
    if value in (None, "", "M"):
        return None
    text = str(value).strip().rstrip("+")
    try:
        result = float(text)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def fetch_cache(url: str, *, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "polymeteo-weather-event-shadow/1.0",
            "Accept": "application/octet-stream",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def read_cache_rows(payload: bytes) -> Iterable[dict[str, str]]:
    decoded = gzip.decompress(payload).decode("utf-8", errors="replace")
    yield from csv.DictReader(io.StringIO(decoded))


def angular_change(first: float | None, second: float | None) -> float | None:
    if first is None or second is None:
        return None
    return abs((second - first + 180.0) % 360.0 - 180.0)


def tokens(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple, set)):
        return tuple(str(part).upper() for part in value if str(part))
    return tuple(part.upper() for part in str(value or "").split() if part)


def has_any(items: tuple[str, ...], markers: tuple[str, ...]) -> bool:
    return any(any(marker in item for marker in markers) for item in items)


def raw_weather_tokens(raw_text: str) -> tuple[str, ...]:
    output: list[str] = []
    for token in str(raw_text or "").upper().split():
        cleaned = token.strip()
        if cleaned in {"VCSH", "VCTS"} or re.fullmatch(
            r"(?:VC)?[-+]?(?:(?:MI|PR|BC|DR|BL|SH|TS|FZ)?"
            r"(?:DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY)+)",
            cleaned,
        ):
            output.append(cleaned)
    return tuple(output)


def raw_sky_layers(raw_text: str) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for cover, height, suffix in re.findall(
        r"\b(FEW|SCT|BKN|OVC|VV)(\d{3})(CB|TCU)?\b",
        str(raw_text or "").upper(),
    ):
        output.append(
            {
                "cover": f"{cover}{height}{suffix}",
                "base_ft_agl": int(height) * 100,
            }
        )
    if not output:
        clear = re.search(r"\b(CLR|SKC|NSC|NCD)\b", str(raw_text or "").upper())
        if clear:
            output.append({"cover": clear.group(1), "base_ft_agl": None})
    return output


def normalize_row(raw: dict[str, str], *, received_at_utc: str) -> dict[str, Any]:
    raw_text = raw.get("raw_text") or ""
    weather = tokens(raw.get("wx_string")) or raw_weather_tokens(raw_text)
    pressure = number(raw.get("sea_level_pressure_mb"))
    if pressure is None:
        altimeter = number(raw.get("altim_in_hg"))
        pressure = round(altimeter * 33.8638866667, 2) if altimeter else None
    sky = []
    if raw.get("sky_cover"):
        sky.append(
            {
                "cover": raw.get("sky_cover") or "",
                "base_ft_agl": number(raw.get("cloud_base_ft_agl")),
            }
        )
    else:
        sky = raw_sky_layers(raw_text)
    return {
        "icao": str(raw.get("station_id") or "").upper(),
        "raw_text": raw_text,
        "observed_at_utc": raw.get("observation_time") or "",
        "first_received_at_utc": received_at_utc,
        "temp_c": number(raw.get("temp_c")),
        "dew_point_c": number(raw.get("dewpoint_c")),
        "wind_direction_deg": number(raw.get("wind_dir_degrees")),
        "wind_speed_kt": number(raw.get("wind_speed_kt")),
        "wind_gust_kt": number(raw.get("wind_gust_kt")),
        "visibility_sm": number(raw.get("visibility_statute_mi")),
        "pressure_hpa": pressure,
        "precip_1h_mm": (
            round(number(raw.get("precip_in")) * 25.4, 3)
            if number(raw.get("precip_in")) is not None
            else None
        ),
        "snow_depth_mm": (
            round(number(raw.get("snow_in")) * 25.4, 3)
            if number(raw.get("snow_in")) is not None
            else None
        ),
        "phenomena": list(weather),
        "sky": sky,
    }


def closest_prior(
    history: list[dict[str, Any]],
    current: dict[str, Any],
    horizon_minutes: int,
) -> dict[str, Any] | None:
    current_time = parse_time(current.get("observed_at_utc", ""))
    if current_time is None:
        return None
    candidates: list[tuple[float, dict[str, Any]]] = []
    for row in history:
        observed = parse_time(row.get("observed_at_utc", ""))
        if observed is None or observed >= current_time:
            continue
        age = (current_time - observed).total_seconds() / 60.0
        tolerance = max(8.0, min(25.0, horizon_minutes * 0.5))
        if abs(age - horizon_minutes) <= tolerance:
            candidates.append((abs(age - horizon_minutes), row))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def delta(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    if not previous:
        return {}
    output: dict[str, Any] = {}
    for target, field in (
        ("temperature_c", "temp_c"),
        ("dew_point_c", "dew_point_c"),
        ("wind_speed_kt", "wind_speed_kt"),
        ("wind_gust_kt", "wind_gust_kt"),
        ("pressure_hpa", "pressure_hpa"),
        ("visibility_sm", "visibility_sm"),
        ("precip_1h_mm", "precip_1h_mm"),
    ):
        before = number(previous.get(field))
        after = number(current.get(field))
        output[target] = (
            round(after - before, 3)
            if before is not None and after is not None
            else None
        )
    output["wind_direction_change_deg"] = angular_change(
        number(previous.get("wind_direction_deg")),
        number(current.get("wind_direction_deg")),
    )
    return output


def event_flags(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
    deltas: dict[str, dict[str, Any]],
) -> list[str]:
    now_wx = tokens(current.get("phenomena"))
    before_wx = tokens((previous or {}).get("phenomena"))
    flags: list[str] = []
    now_precip = has_any(now_wx, PRECIP_TOKENS)
    before_precip = has_any(before_wx, PRECIP_TOKENS)
    if previous is not None and now_precip and not before_precip:
        flags.append("precipitation_started")
    if previous is not None and before_precip and not now_precip:
        flags.append("precipitation_ended")
    if has_any(now_wx, THUNDER_TOKENS):
        flags.append("thunderstorm_active")
    sky_tokens = tokens(
        " ".join(
            str(layer.get("cover") or "")
            for layer in (current.get("sky") or [])
            if isinstance(layer, dict)
        )
    )
    if has_any(sky_tokens, ("CB", "TCU")):
        flags.append("convective_cloud_active")
    if has_any(now_wx, SNOW_TOKENS):
        flags.append("snow_or_freezing_precipitation")
    if has_any(now_wx, AEROSOL_TOKENS):
        flags.append("smoke_dust_or_haze")
    d30 = deltas.get("30m") or {}
    d60 = deltas.get("60m") or {}
    visibility_gain = d30.get("visibility_sm")
    if (
        has_any(before_wx, FOG_TOKENS)
        and not has_any(now_wx, FOG_TOKENS)
    ) or (visibility_gain is not None and visibility_gain >= 3.0):
        flags.append("fog_or_mist_clearing")
    temp_drop = d30.get("temperature_c")
    pressure_rise = d30.get("pressure_hpa")
    wind_gain = d30.get("wind_speed_kt")
    wind_turn = d30.get("wind_direction_change_deg")
    if (
        temp_drop is not None
        and temp_drop <= -1.0
        and (
            (pressure_rise is not None and pressure_rise >= 0.8)
            or (wind_gain is not None and wind_gain >= 5.0)
            or (wind_turn is not None and wind_turn >= 45.0)
        )
    ):
        flags.append("convective_outflow_candidate")
    if (
        temp_drop is not None
        and temp_drop <= -1.5
        and pressure_rise is not None
        and pressure_rise >= 1.0
        and wind_turn is not None
        and wind_turn >= 45.0
    ):
        flags.append("cold_front_passage_candidate")
    if (
        not now_precip
        and (
            "precipitation_ended" in flags
            or has_any(before_wx, PRECIP_TOKENS)
        )
        and d60.get("temperature_c") is not None
        and d60["temperature_c"] >= 0.5
    ):
        flags.append("post_rain_reheating_candidate")
    return flags


def enrich_observation(
    current: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    earlier = [
        row for row in history
        if row.get("observed_at_utc") != current.get("observed_at_utc")
    ]
    prior = max(
        earlier,
        key=lambda row: parse_time(row.get("observed_at_utc", ""))
        or datetime.min.replace(tzinfo=timezone.utc),
        default=None,
    )
    deltas = {
        f"{horizon}m": delta(
            current,
            closest_prior(earlier, current, horizon),
        )
        for horizon in HORIZONS_MINUTES
    }
    output = dict(current)
    output["deltas"] = deltas
    flags = event_flags(current, prior, deltas)
    current_time = parse_time(current.get("observed_at_utc", ""))
    recent_precip_rows = []
    recent_thunder_rows = []
    if current_time is not None:
        for row in earlier:
            observed = parse_time(row.get("observed_at_utc", ""))
            if observed is None:
                continue
            age = (current_time - observed).total_seconds() / 60.0
            if age < 0.0 or age > 60.0:
                continue
            row_weather = tokens(row.get("phenomena"))
            if has_any(row_weather, PRECIP_TOKENS):
                recent_precip_rows.append((age, row))
            if has_any(row_weather, THUNDER_TOKENS):
                recent_thunder_rows.append((age, row))
    minutes_since_precip = (
        round(min(age for age, _row in recent_precip_rows), 3)
        if recent_precip_rows
        else None
    )
    current_precip = has_any(tokens(current.get("phenomena")), PRECIP_TOKENS)
    warming = any(
        number((deltas.get(horizon) or {}).get("temperature_c")) is not None
        and number((deltas.get(horizon) or {}).get("temperature_c")) >= 0.5
        for horizon in ("30m", "60m")
    )
    if (
        not current_precip
        and minutes_since_precip is not None
        and warming
        and "post_rain_reheating_candidate" not in flags
    ):
        flags.append("post_rain_reheating_candidate")
    output["recent_precipitation_60m"] = bool(
        current_precip or recent_precip_rows
    )
    output["minutes_since_precipitation"] = (
        0.0 if current_precip else minutes_since_precip
    )
    output["recent_thunderstorm_60m"] = bool(
        has_any(tokens(current.get("phenomena")), THUNDER_TOKENS)
        or recent_thunder_rows
    )
    output["event_flags"] = flags
    return output


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def run(args: argparse.Namespace, *, cache_payload: bytes | None = None) -> dict[str, Any]:
    received = utc_now()
    stations = load_stations(args.station_source)
    state = (
        json.loads(args.state.read_text(encoding="utf-8"))
        if args.state.exists()
        else {"schema_version": SCHEMA, "history": {}, "safety": SAFETY}
    )
    history_by_station = dict(state.get("history") or {})
    try:
        payload = cache_payload if cache_payload is not None else fetch_cache(
            args.cache_url,
            timeout=args.timeout,
        )
    except OSError as exc:
        if not args.output.exists():
            raise
        preserved = json.loads(args.output.read_text(encoding="utf-8"))
        preserved["refresh_attempted_at_utc"] = received
        preserved["refresh_status"] = "last_good_preserved"
        preserved["refresh_error"] = f"{type(exc).__name__}: {exc}"
        preserved["safety"] = SAFETY
        atomic_json(args.output, preserved)
        return preserved
    latest_raw: dict[str, dict[str, Any]] = {}
    for raw in read_cache_rows(payload):
        icao = str(raw.get("station_id") or "").upper()
        if icao not in stations:
            continue
        row = normalize_row(raw, received_at_utc=received)
        old = latest_raw.get(icao)
        if old is None or (
            parse_time(row["observed_at_utc"])
            and parse_time(old["observed_at_utc"])
            and parse_time(row["observed_at_utc"]) > parse_time(old["observed_at_utc"])
        ):
            latest_raw[icao] = row

    output_rows: dict[str, dict[str, Any]] = {}
    new_observations: list[dict[str, Any]] = []
    for icao, current in latest_raw.items():
        history = list(history_by_station.get(icao) or [])
        matching = next(
            (
                row for row in history
                if row.get("observed_at_utc") == current.get("observed_at_utc")
                and row.get("raw_text") == current.get("raw_text")
            ),
            None,
        )
        if matching:
            current["first_received_at_utc"] = matching.get(
                "first_received_at_utc",
                current["first_received_at_utc"],
            )
        else:
            history.append(current)
            new_observations.append(current)
        current_observed = parse_time(current.get("observed_at_utc", ""))
        reference_timestamp = (
            current_observed.timestamp()
            if current_observed is not None
            else datetime.now(timezone.utc).timestamp()
        )
        cutoff = reference_timestamp - args.history_hours * 3600
        history = [
            row for row in history
            if parse_time(row.get("observed_at_utc", ""))
            and parse_time(row["observed_at_utc"]).timestamp() >= cutoff
        ][-args.max_history_rows:]
        history_by_station[icao] = history
        enriched = enrich_observation(current, history)
        enriched["city"] = (
            stations[icao].get("name")
            or stations[icao].get("city")
            or icao
        )
        enriched["source"] = "aviationweather.gov METAR cache"
        enriched["source_cutoff_utc"] = enriched["first_received_at_utc"]
        output_rows[icao] = enriched

    state.update({
        "schema_version": SCHEMA,
        "updated_at_utc": received,
        "history": history_by_station,
        "safety": SAFETY,
    })
    atomic_json(args.state, state)
    ages = []
    now = parse_time(received)
    for row in output_rows.values():
        observed = parse_time(row.get("observed_at_utc", ""))
        if now and observed:
            row["observation_age_minutes"] = round(
                max(0.0, (now - observed).total_seconds() / 60.0),
                3,
            )
            ages.append(row["observation_age_minutes"])
    result = {
        "schema_version": SCHEMA,
        "generated_at_utc": received,
        "source_url": args.cache_url,
        "rows": output_rows,
        "coverage": {
            "configured_stations": len(stations),
            "stations_in_cache": len(output_rows),
            "fresh_20m": sum(age <= 20 for age in ages),
            "fresh_35m": sum(age <= 35 for age in ages),
            "new_observations": len(new_observations),
            "stations_with_event_flags": sum(
                bool(row.get("event_flags")) for row in output_rows.values()
            ),
        },
        "safety": SAFETY,
    }
    atomic_json(args.output, result)
    args.journal.parent.mkdir(parents=True, exist_ok=True)
    with args.journal.open("a", encoding="utf-8") as stream:
        for row in output_rows.values():
            if any(
                item.get("observed_at_utc") == row.get("observed_at_utc")
                and item.get("icao") == row.get("icao")
                for item in new_observations
            ):
                stream.write(json.dumps({
                    "schema_version": SCHEMA,
                    "recorded_at_utc": received,
                    **row,
                    "safety": SAFETY,
                }, ensure_ascii=False) + "\n")
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--cache-url", default=CACHE_URL)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--history-hours", type=float, default=6.0)
    parser.add_argument("--max-history-rows", type=int, default=36)
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
