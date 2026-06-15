#!/usr/bin/env python3
from __future__ import annotations

"""Run a Polymeteo 2.0 Herbie metadata probe.

This script is shadow-only. It checks whether Herbie can see a small global
temperature field and, optionally, downloads only the 2 m temperature GRIB
message for a tiny extraction test.
"""

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


TMP_2M_SEARCH = ":TMP:2 m above ground:"
DEFAULT_CACHE_DIR = Path("/private/tmp/polymeteo2_herbie_cache")
DEFAULT_JSONL_PATH = BASE_DIR / "data" / "polymeteo2_herbie_shadow.jsonl"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probe_latest.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probe_latest.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probe_latest.md"


PILOT_CITIES: Mapping[str, Mapping[str, Any]] = {
    "UUWW": {"city": "Moscow", "lat": 55.5953, "lon": 37.2617, "tz": "Europe/Moscow"},
    "LLBG": {"city": "Tel Aviv", "lat": 32.0055, "lon": 34.8854, "tz": "Asia/Jerusalem"},
    "LTFM": {"city": "Istanbul", "lat": 41.2753, "lon": 28.7519, "tz": "Europe/Istanbul"},
    "SBGR": {"city": "Sao Paulo", "lat": -23.4356, "lon": -46.4731, "tz": "America/Sao_Paulo"},
    "EGLC": {"city": "London", "lat": 51.5048, "lon": 0.0495, "tz": "Europe/London"},
    "LIMC": {"city": "Milan", "lat": 45.6306, "lon": 8.7281, "tz": "Europe/Rome"},
    "CYYZ": {"city": "Toronto", "lat": 43.6777, "lon": -79.6248, "tz": "America/Toronto"},
    "NZWN": {"city": "Wellington", "lat": -41.3272, "lon": 174.8050, "tz": "Pacific/Auckland"},
    "OEJN": {"city": "Jeddah", "lat": 21.6796, "lon": 39.1565, "tz": "Asia/Riyadh"},
    "OPKC": {"city": "Karachi", "lat": 24.9065, "lon": 67.1608, "tz": "Asia/Karachi"},
    "VILK": {"city": "Lucknow", "lat": 26.7606, "lon": 80.8893, "tz": "Asia/Kolkata"},
    "RCSS": {"city": "Taipei", "lat": 25.0694, "lon": 121.5525, "tz": "Asia/Taipei"},
    "FACT": {"city": "Cape Town", "lat": -33.9696, "lon": 18.5972, "tz": "Africa/Johannesburg"},
    "ZGSZ": {"city": "Shenzhen", "lat": 22.6393, "lon": 113.8107, "tz": "Asia/Shanghai"},
    "KBKF": {"city": "Denver / Buckley", "lat": 39.7017, "lon": -104.7518, "tz": "America/Denver"},
    "KDAL": {"city": "Dallas", "lat": 32.8471, "lon": -96.8518, "tz": "America/Chicago"},
    "KAUS": {"city": "Austin", "lat": 30.1975, "lon": -97.6664, "tz": "America/Chicago"},
    "KATL": {"city": "Atlanta", "lat": 33.6407, "lon": -84.4277, "tz": "America/New_York"},
    "KHOU": {"city": "Houston", "lat": 29.6454, "lon": -95.2789, "tz": "America/Chicago"},
    "KORD": {"city": "Chicago", "lat": 41.9742, "lon": -87.9073, "tz": "America/Chicago"},
    "KSEA": {"city": "Seattle", "lat": 47.4502, "lon": -122.3088, "tz": "America/Los_Angeles"},
    "KSFO": {"city": "San Francisco", "lat": 37.6213, "lon": -122.3790, "tz": "America/Los_Angeles"},
    "KLAX": {"city": "Los Angeles", "lat": 33.9416, "lon": -118.4085, "tz": "America/Los_Angeles"},
    "KLGA": {"city": "New York / LaGuardia", "lat": 40.7769, "lon": -73.8740, "tz": "America/New_York"},
    "KMIA": {"city": "Miami", "lat": 25.7959, "lon": -80.2871, "tz": "America/New_York"},
    "MMMX": {"city": "Mexico City", "lat": 19.4363, "lon": -99.0721, "tz": "America/Mexico_City"},
    "SAEZ": {"city": "Buenos Aires", "lat": -34.8222, "lon": -58.5358, "tz": "America/Argentina/Buenos_Aires"},
    "HKO": {"city": "Hong Kong", "lat": 22.3027, "lon": 114.1747, "tz": "Asia/Hong_Kong"},
    "WSSS": {"city": "Singapore", "lat": 1.3644, "lon": 103.9915, "tz": "Asia/Singapore"},
    "WMKK": {"city": "Kuala Lumpur", "lat": 2.7456, "lon": 101.7099, "tz": "Asia/Kuala_Lumpur"},
    "RPLL": {"city": "Manila", "lat": 14.5086, "lon": 121.0197, "tz": "Asia/Manila"},
    "ZBAA": {"city": "Beijing", "lat": 40.0799, "lon": 116.6031, "tz": "Asia/Shanghai"},
    "ZHHH": {"city": "Wuhan", "lat": 30.7838, "lon": 114.2081, "tz": "Asia/Shanghai"},
    "ZSQD": {"city": "Qingdao", "lat": 36.3619, "lon": 120.0882, "tz": "Asia/Shanghai"},
    "ZUUU": {"city": "Chengdu", "lat": 30.5785, "lon": 103.9471, "tz": "Asia/Shanghai"},
    "ZUCK": {"city": "Chongqing", "lat": 29.7192, "lon": 106.6417, "tz": "Asia/Shanghai"},
    "ZSPD": {"city": "Shanghai", "lat": 31.14, "lon": 121.81, "tz": "Asia/Shanghai"},
    "RJTT": {"city": "Tokyo", "lat": 35.5494, "lon": 139.7798, "tz": "Asia/Tokyo"},
    "RKSI": {"city": "Seoul", "lat": 37.4691, "lon": 126.4505, "tz": "Asia/Seoul"},
    "RKPK": {"city": "Busan", "lat": 35.1795, "lon": 128.9382, "tz": "Asia/Seoul"},
    "EDDM": {"city": "Munich", "lat": 48.3667, "lon": 11.7833, "tz": "Europe/Berlin"},
    "LFPB": {"city": "Paris", "lat": 48.9694, "lon": 2.4414, "tz": "Europe/Paris"},
    "EPWA": {"city": "Warsaw", "lat": 52.17, "lon": 21.01, "tz": "Europe/Warsaw"},
    "EHAM": {"city": "Amsterdam", "lat": 52.31, "lon": 4.76, "tz": "Europe/Amsterdam"},
    "LEMD": {"city": "Madrid", "lat": 40.45, "lon": -3.70, "tz": "Europe/Madrid"},
    "LTAC": {"city": "Ankara", "lat": 39.93, "lon": 32.99, "tz": "Europe/Istanbul"},
    "EFHK": {"city": "Helsinki", "lat": 60.32, "lon": 25.20, "tz": "Europe/Helsinki"},
}
DEFAULT_CITY_CODES = "UUWW,LLBG,LTFM,SBGR,EGLC,LIMC,CYYZ,NZWN,OEJN,OPKC,VILK,RCSS,FACT,ZGSZ,KBKF,KDAL,KAUS,KATL,KHOU,KORD,KSEA,KSFO,KLAX,KLGA,KMIA,MMMX,SAEZ,HKO,WSSS,WMKK,RPLL,ZBAA,ZHHH,ZSQD,ZUUU,ZUCK,ZSPD,RJTT,RKSI,RKPK,EDDM,LFPB,EPWA,EHAM,LEMD,LTAC,EFHK"


@dataclass(frozen=True)
class HerbieModelSpec:
    model_id: str
    model: str
    product: str
    member: Optional[str]
    priority: Tuple[str, ...]


GEFS_ATMOS25_MEMBERS: Sequence[str] = ("c00", "p01", "p02", "p03", "p04", "p05")


def gefs_atmos25_spec(member: str) -> HerbieModelSpec:
    return HerbieModelSpec(
        model_id=f"gefs_{member}_atmos25",
        model="gefs",
        product="atmos.25",
        member=member,
        priority=("aws", "google", "azure", "nomads"),
    )


MODEL_SPECS: Sequence[HerbieModelSpec] = (
    *(gefs_atmos25_spec(member) for member in GEFS_ATMOS25_MEMBERS),
    HerbieModelSpec(
        model_id="gfs_pgrb2_0p25",
        model="gfs",
        product="pgrb2.0p25",
        member=None,
        priority=("aws", "google", "azure", "nomads"),
    ),
)


def parse_csv_ints(raw: str) -> List[int]:
    values: List[int] = []
    for chunk in str(raw or "").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        values.append(int(chunk))
    return values


def parse_csv_strings(raw: str) -> List[str]:
    return [chunk.strip().upper() for chunk in str(raw or "").split(",") if chunk.strip()]


def floor_cycle(now_utc: datetime, interval_hours: int = 6) -> datetime:
    now = now_utc.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hour = (now.hour // interval_hours) * interval_hours
    return now.replace(hour=hour)


def candidate_cycles(now_utc: datetime, *, lookback: int = 6, delay_hours: int = 6) -> List[datetime]:
    start = floor_cycle(now_utc) - timedelta(hours=delay_hours)
    return [start - timedelta(hours=6 * idx) for idx in range(max(1, lookback))]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _safe_error(exc: BaseException) -> str:
    message = str(exc).splitlines()[0] if str(exc) else repr(exc)
    return f"{type(exc).__name__}: {message}"


def _as_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def normalize_target_lon(target_lon: float, coord_values: Any) -> float:
    lon = float(target_lon)
    try:
        max_lon = float(coord_values.max())
        min_lon = float(coord_values.min())
    except Exception:
        return lon
    if max_lon > 180 and lon < 0:
        return lon + 360
    if min_lon < 0 and lon > 180:
        return lon - 360
    return lon


def _temperature_var_name(ds: Any) -> Optional[str]:
    preferred = ("t2m", "t", "tmp", "TMP")
    data_vars = list(getattr(ds, "data_vars", {}) or {})
    for name in preferred:
        if name in data_vars:
            return name
    return data_vars[0] if data_vars else None


def extract_city_temperature_c(ds: Any, *, lat: float, lon: float) -> Dict[str, Any]:
    var_name = _temperature_var_name(ds)
    if not var_name:
        return {"status": "error", "error": "no_data_variable"}

    arr = ds[var_name]
    coord_names = set(getattr(ds, "coords", {}) or {})
    lat_name = "latitude" if "latitude" in coord_names else "lat" if "lat" in coord_names else None
    lon_name = "longitude" if "longitude" in coord_names else "lon" if "lon" in coord_names else None
    if not lat_name or not lon_name:
        return {"status": "error", "error": "missing_lat_lon_coords", "variable": var_name}

    target_lon = normalize_target_lon(lon, ds[lon_name])
    try:
        point = arr.sel({lat_name: lat, lon_name: target_lon}, method="nearest")
        value = _as_float(point.values)
        nearest_lat = _as_float(point[lat_name].values)
        nearest_lon = _as_float(point[lon_name].values)
    except Exception as exc:
        return {"status": "error", "error": _safe_error(exc), "variable": var_name}

    if value is None:
        return {"status": "error", "error": "temperature_value_not_numeric", "variable": var_name}

    units = str(getattr(arr, "attrs", {}).get("units") or "").lower()
    temp_c = value - 273.15 if units in {"k", "kelvin"} or value > 100 else value
    return {
        "status": "ok",
        "variable": var_name,
        "temperature_c": round(float(temp_c), 2),
        "raw_value": round(float(value), 2),
        "units": units or "unknown",
        "nearest_lat": nearest_lat,
        "nearest_lon": nearest_lon,
    }


def _spec_kwargs(spec: HerbieModelSpec) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "model": spec.model,
        "product": spec.product,
        "priority": list(spec.priority),
    }
    if spec.member is not None:
        kwargs["member"] = spec.member
    return kwargs


def make_herbie(spec: HerbieModelSpec, *, cycle: datetime, fxx: int, cache_dir: Path, verbose: bool = False) -> Any:
    from herbie import Herbie

    # Herbie model templates compare against naive datetime constants.
    cycle_naive_utc = cycle.astimezone(timezone.utc).replace(tzinfo=None)
    return Herbie(
        cycle_naive_utc,
        fxx=fxx,
        save_dir=cache_dir,
        verbose=verbose,
        **_spec_kwargs(spec),
    )


def probe_metadata(
    spec: HerbieModelSpec,
    *,
    cycle: datetime,
    fxx: int,
    cache_dir: Path,
) -> Tuple[Dict[str, Any], Optional[Any]]:
    try:
        herbie_file = make_herbie(spec, cycle=cycle, fxx=fxx, cache_dir=cache_dir)
        inventory = herbie_file.inventory(TMP_2M_SEARCH, verbose=False)
        matches = int(len(inventory))
        ok = bool(herbie_file.grib and herbie_file.idx and matches > 0)
        row = {
            "status": "metadata_ok" if ok else "metadata_no_match",
            "error": "",
            "model_id": spec.model_id,
            "model": spec.model,
            "product": spec.product,
            "member": spec.member or "",
            "cycle_utc": _iso(cycle),
            "fxx": fxx,
            "valid_utc": _iso(cycle + timedelta(hours=fxx)),
            "grib_source": str(getattr(herbie_file, "grib_source", "") or ""),
            "idx_source": str(getattr(herbie_file, "idx_source", "") or ""),
            "grib_url": str(getattr(herbie_file, "grib", "") or ""),
            "idx_url": str(getattr(herbie_file, "idx", "") or ""),
            "inventory_matches": matches,
            "search": TMP_2M_SEARCH,
        }
        return row, herbie_file if ok else None
    except Exception as exc:
        return {
            "status": "metadata_error",
            "error": _safe_error(exc),
            "model_id": spec.model_id,
            "model": spec.model,
            "product": spec.product,
            "member": spec.member or "",
            "cycle_utc": _iso(cycle),
            "fxx": fxx,
            "valid_utc": _iso(cycle + timedelta(hours=fxx)),
            "grib_source": "",
            "idx_source": "",
            "grib_url": "",
            "idx_url": "",
            "inventory_matches": 0,
            "search": TMP_2M_SEARCH,
        }, None


def city_rows_from_probe(
    metadata: Mapping[str, Any],
    *,
    generated_at: str,
    phase: str,
    city_codes: Sequence[str],
    extra_by_city: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for icao in city_codes:
        profile = PILOT_CITIES[icao]
        extra = dict((extra_by_city or {}).get(icao, {}))
        row = {
            "schema_version": 1,
            "generated_at_utc": generated_at,
            "mode": "shadow_only",
            "phase": phase,
            "icao": icao,
            "city": profile["city"],
            "lat": profile["lat"],
            "lon": profile["lon"],
            **metadata,
            **extra,
        }
        rows.append(row)
    return rows


def run_probe(
    *,
    city_codes: Sequence[str],
    fxx_values: Sequence[int],
    cycle_lookback: int,
    cycle_delay_hours: int,
    download_tiny: bool,
    cache_dir: Path,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    generated_at = _iso(datetime.now(timezone.utc))
    now = now_utc or datetime.now(timezone.utc)
    cycles = candidate_cycles(now, lookback=cycle_lookback, delay_hours=cycle_delay_hours)
    attempts: List[Dict[str, Any]] = []
    selected_metadata: Optional[Dict[str, Any]] = None
    selected_herbie: Optional[Any] = None

    for spec in MODEL_SPECS:
        for cycle in cycles:
            for fxx in fxx_values:
                metadata, herbie_file = probe_metadata(spec, cycle=cycle, fxx=fxx, cache_dir=cache_dir)
                attempts.append(metadata)
                if herbie_file is not None:
                    selected_metadata = metadata
                    selected_herbie = herbie_file
                    break
            if selected_herbie is not None:
                break
        if selected_herbie is not None:
            break

    metadata_rows: List[Dict[str, Any]] = []
    if selected_metadata:
        metadata_rows = city_rows_from_probe(
            selected_metadata,
            generated_at=generated_at,
            phase="metadata_probe",
            city_codes=city_codes,
        )

    download_rows: List[Dict[str, Any]] = []
    download_error = ""
    if download_tiny and selected_herbie is not None and selected_metadata is not None:
        try:
            ds = selected_herbie.xarray(TMP_2M_SEARCH, save_dir=cache_dir, remove_grib=False, overwrite=False)
            if isinstance(ds, list):
                ds = ds[0]
            local_grib = str(getattr(ds, "attrs", {}).get("local_grib") or "")
            local_size_bytes = Path(local_grib).stat().st_size if local_grib and Path(local_grib).exists() else None
            extra: Dict[str, Mapping[str, Any]] = {}
            for icao in city_codes:
                profile = PILOT_CITIES[icao]
                extracted = extract_city_temperature_c(ds, lat=float(profile["lat"]), lon=float(profile["lon"]))
                extra[icao] = {
                    "download_status": extracted.pop("status", "unknown"),
                    "download_error": extracted.pop("error", ""),
                    "local_grib": local_grib,
                    "local_grib_size_bytes": local_size_bytes,
                    **extracted,
                }
            download_rows = city_rows_from_probe(
                selected_metadata,
                generated_at=generated_at,
                phase="tiny_download",
                city_codes=city_codes,
                extra_by_city=extra,
            )
        except Exception as exc:
            download_error = _safe_error(exc)

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "shadow_only",
        "search": TMP_2M_SEARCH,
        "cache_dir": str(cache_dir),
        "cities": list(city_codes),
        "fxx_values": list(fxx_values),
        "cycle_lookback": cycle_lookback,
        "cycle_delay_hours": cycle_delay_hours,
        "attempts": attempts,
        "selected": selected_metadata,
        "metadata_rows": metadata_rows,
        "download_tiny_requested": download_tiny,
        "download_error": download_error,
        "download_rows": download_rows,
    }


def write_json(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(rows: Iterable[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "generated_at_utc",
        "phase",
        "icao",
        "city",
        "model_id",
        "cycle_utc",
        "fxx",
        "valid_utc",
        "status",
        "inventory_matches",
        "grib_source",
        "idx_source",
        "download_status",
        "temperature_c",
        "nearest_lat",
        "nearest_lon",
        "local_grib_size_bytes",
        "error",
        "download_error",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_markdown(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    selected = payload.get("selected") or {}
    metadata_rows = list(payload.get("metadata_rows") or [])
    download_rows = list(payload.get("download_rows") or [])
    attempts = list(payload.get("attempts") or [])
    selected_status = selected.get("status") or "not_found"
    lines = [
        "# Polymeteo 2.0 Herbie Probe",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Search: `{payload.get('search')}`",
        f"Cache: `{payload.get('cache_dir')}`",
        "",
        "## Bottom Line",
        "",
    ]
    if selected:
        lines.append(
            "- Metadata probe is clean: `{model_id}` `{cycle}` F{fxx} via GRIB `{grib}` / IDX `{idx}`.".format(
                model_id=selected.get("model_id"),
                cycle=selected.get("cycle_utc"),
                fxx=selected.get("fxx"),
                grib=selected.get("grib_source"),
                idx=selected.get("idx_source"),
            )
        )
    else:
        lines.append("- Metadata probe did not find a usable 2 m temperature field.")
    if payload.get("download_tiny_requested"):
        if download_rows:
            lines.append("- Tiny shadow download succeeded and extracted city-level 2 m temperature.")
        else:
            lines.append(f"- Tiny shadow download did not produce rows: `{payload.get('download_error') or 'unknown'}`")
    else:
        lines.append("- Tiny shadow download was not requested.")

    lines.extend(
        [
            "",
            "## Selected Metadata Rows",
            "",
            "| City | Model | Cycle | FXX | Valid | Status | Source | Matches |",
            "|---|---|---|---:|---|---|---|---:|",
        ]
    )
    for row in metadata_rows:
        lines.append(
            "| {city} | `{model}` | `{cycle}` | {fxx} | `{valid}` | {status} | {source}/{idx} | {matches} |".format(
                city=row.get("city"),
                model=row.get("model_id"),
                cycle=row.get("cycle_utc"),
                fxx=row.get("fxx"),
                valid=row.get("valid_utc"),
                status=row.get("status"),
                source=row.get("grib_source"),
                idx=row.get("idx_source"),
                matches=row.get("inventory_matches"),
            )
        )

    lines.extend(
        [
            "",
            "## Tiny Download Extraction",
            "",
            "| City | Status | T2M | Grid point | File bytes | Error |",
            "|---|---|---:|---|---:|---|",
        ]
    )
    if download_rows:
        for row in download_rows:
            grid = "—"
            if row.get("nearest_lat") is not None and row.get("nearest_lon") is not None:
                grid = f"{row.get('nearest_lat')}, {row.get('nearest_lon')}"
            lines.append(
                "| {city} | {status} | {temp} | {grid} | {size} | {error} |".format(
                    city=row.get("city"),
                    status=row.get("download_status") or "—",
                    temp=row.get("temperature_c", "—"),
                    grid=grid,
                    size=row.get("local_grib_size_bytes") or "—",
                    error=row.get("download_error") or "—",
                )
            )
    else:
        lines.append("| — | — | — | — | — | — |")

    lines.extend(
        [
            "",
            "## Attempts",
            "",
            "| Model | Cycle | FXX | Status | Error |",
            "|---|---|---:|---|---|",
        ]
    )
    for row in attempts:
        lines.append(
            "| `{model}` | `{cycle}` | {fxx} | {status} | {error} |".format(
                model=row.get("model_id"),
                cycle=row.get("cycle_utc"),
                fxx=row.get("fxx"),
                status=row.get("status"),
                error=row.get("error") or "—",
            )
        )

    lines.extend(
        [
            "",
            "## Next Actions",
            "",
            "1. If the tiny extraction is stable, expand lead times for the same model in shadow mode.",
            "2. Add multiple GEFS members only after one member is clean.",
            "3. Score extracted values before adding them to the bucket probability surface.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def output_rows(payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    return list(payload.get("metadata_rows") or []) + list(payload.get("download_rows") or [])


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", default=DEFAULT_CITY_CODES)
    parser.add_argument("--fxx", default="6,12,18,24")
    parser.add_argument("--cycle-lookback", type=int, default=6)
    parser.add_argument("--cycle-delay-hours", type=int, default=6)
    parser.add_argument("--download-tiny", action="store_true")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--jsonl", type=Path, default=DEFAULT_JSONL_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    city_codes = parse_csv_strings(args.cities)
    unknown = [icao for icao in city_codes if icao not in PILOT_CITIES]
    if unknown:
        raise SystemExit(f"Unknown pilot cities: {', '.join(unknown)}")

    payload = run_probe(
        city_codes=city_codes,
        fxx_values=parse_csv_ints(args.fxx),
        cycle_lookback=args.cycle_lookback,
        cycle_delay_hours=args.cycle_delay_hours,
        download_tiny=args.download_tiny,
        cache_dir=args.cache_dir,
    )
    rows = output_rows(payload)
    write_json(payload, args.json)
    write_csv(rows, args.csv)
    write_markdown(payload, args.markdown)
    if rows:
        write_jsonl(rows, args.jsonl)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    print(args.jsonl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
