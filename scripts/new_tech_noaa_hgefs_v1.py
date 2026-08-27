#!/usr/bin/env python3
"""NOAA GEFS + AIGEFS 62-member research-only shadow ensemble.

The module never imports trading code and never reads or writes paper state.
It uses byte ranges selected from NOAA ``.idx`` files, so only the 2 m TMP
GRIB message is downloaded for the requested members and 6-hour leads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo


SCHEMA = "hgefs_shadow_snapshot_v1"
REQUEST_SCHEMA = "hgefs_shadow_request_v1"
BOUNDARY_ID = "NEW_TECH_ENSEMBLE_SHADOW_UNIFIED_V2_20260827T201500Z"
TASK_ID = "new_tech_noaa_hgefs_v1"
PUBLISH_RELATIVE_ROOT = "new_tech_ensemble_shadow_v1/noaa_hgefs"
NOAA_ROOT = "https://nomads.ncep.noaa.gov/pub/data/nccf/com"
SAFETY = {
    "shadow_only": True,
    "decision_influence": False,
    "paper_entry_allowed": False,
    "live_trading_allowed": False,
    "orders_allowed": False,
    "risk_influence": False,
    "telegram_influence": False,
    "pnl_accounting_influence": False,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_cards(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict) and value.get("transition_event_id"):
                rows.append(value)
    return rows


def _bucket(row: Mapping[str, Any]) -> dict[str, Any] | None:
    interval = row.get("bucket_interval_c")
    label = row.get("bucket_label")
    if not isinstance(interval, dict) or not label:
        return None
    low, high = interval.get("low"), interval.get("high")
    if low is not None and not isinstance(low, (int, float)):
        return None
    if high is not None and not isinstance(high, (int, float)):
        return None
    return {"label": str(label), "low_c": low, "high_c": high}


def build_request(
    ladder: Mapping[str, Any], station_map: Mapping[str, Any], cards: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    stations = station_map.get("stations") or {}
    events: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in ladder.get("rows") or []:
        if not isinstance(row, dict) or row.get("market_unit") != "C" or row.get("side") != "YES":
            continue
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        event_slug = str(row.get("event_slug") or "")
        if not station or not local_date or not event_slug:
            continue
        key = station, local_date, event_slug
        event = events.setdefault(key, {
            "station": station,
            "local_date": local_date,
            "event_slug": event_slug,
            "city": row.get("city"),
            "market_unit": "C",
            "station_mapping": stations.get(station),
            "buckets": [],
            "transition_events": [],
        })
        bucket = _bucket(row)
        if bucket and bucket not in event["buckets"]:
            event["buckets"].append(bucket)

    by_station_date: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for card in cards:
        station = str(card.get("station") or card.get("icao") or "").upper()
        local_date = str(card.get("local_date") or "")
        by_station_date.setdefault((station, local_date), []).append(card)
    for event in events.values():
        for card in by_station_date.get((event["station"], event["local_date"]), []):
            event["transition_events"].append({
                "transition_event_id": card.get("transition_event_id"),
                "canary_card_id": card.get("canary_card_id"),
                "status": card.get("status"),
                "decision_at_utc": (
                    card.get("decision_at_utc")
                    or (card.get("causal_timing") or {}).get("decision_at_utc")
                    or card.get("observer_recorded_at_utc")
                ),
            })
    rows = sorted(events.values(), key=lambda x: (x["local_date"], x["station"], x["event_slug"]))
    source_generation = str(ladder.get("capture_generation_id") or "")
    request_core = {
        "schema_version": REQUEST_SCHEMA,
        "source_generation": source_generation,
        "source_captured_at_utc": ladder.get("captured_at_utc"),
        "events": rows,
    }
    request_id = sha256_bytes(
        json.dumps(request_core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    )
    return {
        **request_core,
        "request_id": request_id,
        "created_at_utc": utc_now(),
        "event_count": len(rows),
        "mapped_event_count": sum(isinstance(row.get("station_mapping"), dict) for row in rows),
        "safety": dict(SAFETY),
    }


def http_bytes(url: str, *, byte_range: tuple[int, int] | None = None, timeout: int = 40) -> bytes:
    headers = {"User-Agent": "Polymeteo-HGEFS-Shadow-V1/1.0"}
    if byte_range is not None:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read()
        if byte_range is not None and len(data) != byte_range[1] - byte_range[0] + 1:
            raise ValueError(f"RANGE_LENGTH_MISMATCH:{url}:{len(data)}")
        return data


def parse_idx(text: str, *, variable: str = "TMP", level: str = "2 m above ground") -> tuple[int, int | None]:
    rows: list[tuple[int, str]] = []
    for line in text.splitlines():
        parts = line.split(":")
        if len(parts) >= 5 and parts[1].isdigit():
            rows.append((int(parts[1]), line))
    for index, (offset, line) in enumerate(rows):
        if f":{variable}:{level}:" in line:
            end = rows[index + 1][0] - 1 if index + 1 < len(rows) else None
            return offset, end
    raise ValueError(f"IDX_FIELD_MISSING:{variable}:{level}")


def member_url(system: str, cycle: datetime, member: int, lead: int) -> str:
    day = cycle.strftime("%Y%m%d")
    hour = cycle.strftime("%H")
    if system == "aigefs":
        return (
            f"{NOAA_ROOT}/aigefs/prod/aigefs.{day}/{hour}/mem{member:03d}/model/atmos/grib2/"
            f"aigefs.t{hour}z.sfc.f{lead:03d}.grib2"
        )
    name = "gec00" if member == 0 else f"gep{member:02d}"
    return (
        f"{NOAA_ROOT}/gens/prod/gefs.{day}/{hour}/atmos/pgrb2sp25/"
        f"{name}.t{hour}z.pgrb2s.0p25.f{lead:03d}"
    )


def cycle_candidates(now: datetime) -> Iterable[datetime]:
    anchor = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    anchor -= timedelta(hours=anchor.hour % 6)
    for back in range(0, 7):
        yield anchor - timedelta(hours=6 * back)


def choose_common_cycle(now: datetime) -> tuple[datetime, dict[str, str]]:
    errors: dict[str, str] = {}
    for cycle in cycle_candidates(now):
        probes = {
            "aigefs": member_url("aigefs", cycle, 30, 0) + ".idx",
            "gefs": member_url("gefs", cycle, 30, 0) + ".idx",
        }
        try:
            for system, url in probes.items():
                http_bytes(url, timeout=15)
            return cycle, probes
        except Exception as error:  # upstream availability is represented in health
            errors[cycle.isoformat()] = f"{type(error).__name__}:{error}"
    raise RuntimeError(f"NO_COMMON_CYCLE:{errors}")


def required_leads(events: Sequence[Mapping[str, Any]], cycle: datetime, max_lead: int = 96) -> list[int]:
    leads: set[int] = set()
    for lead in range(0, max_lead + 1, 6):
        valid = cycle + timedelta(hours=lead)
        for event in events:
            mapping = event.get("station_mapping")
            if not isinstance(mapping, dict):
                continue
            try:
                local = valid.astimezone(ZoneInfo(str(mapping["timezone"]))).date().isoformat()
            except (KeyError, ValueError):
                continue
            if local == event.get("local_date"):
                leads.add(lead)
                break
    return sorted(leads)


def full_local_day_available(cycle: datetime, target_date: date, local_tz: ZoneInfo) -> bool:
    local_midnight = datetime.combine(target_date, datetime.min.time(), tzinfo=local_tz)
    return cycle <= local_midnight.astimezone(timezone.utc)


def regular_global_quarter_degree_index(lat: float, lon: float) -> tuple[int, float, float]:
    row = max(0, min(720, math.floor((90.0 - lat) / 0.25 + 0.5)))
    column = math.floor((lon % 360.0) / 0.25 + 0.5) % 1440
    return row * 1440 + column, 90.0 - row * 0.25, column * 0.25


def nearest_values(message: bytes, points: Sequence[tuple[float, float]]) -> list[dict[str, Any]]:
    try:
        import eccodes
    except ImportError as error:
        raise RuntimeError("ECCODES_REQUIRED") from error
    handle = eccodes.codes_new_from_message(message)
    try:
        contract = {
            "gridType": eccodes.codes_get(handle, "gridType"),
            "Ni": int(eccodes.codes_get(handle, "Ni")),
            "Nj": int(eccodes.codes_get(handle, "Nj")),
            "lat_first": float(eccodes.codes_get(handle, "latitudeOfFirstGridPointInDegrees")),
            "lon_first": float(eccodes.codes_get(handle, "longitudeOfFirstGridPointInDegrees")),
            "i_increment": float(eccodes.codes_get(handle, "iDirectionIncrementInDegrees")),
            "j_increment": float(eccodes.codes_get(handle, "jDirectionIncrementInDegrees")),
            "i_negative": int(eccodes.codes_get(handle, "iScansNegatively")),
            "j_positive": int(eccodes.codes_get(handle, "jScansPositively")),
            "j_consecutive": int(eccodes.codes_get(handle, "jPointsAreConsecutive")),
        }
        expected = {
            "gridType": "regular_ll", "Ni": 1440, "Nj": 721,
            "lat_first": 90.0, "lon_first": 0.0,
            "i_increment": 0.25, "j_increment": 0.25,
            "i_negative": 0, "j_positive": 0, "j_consecutive": 0,
        }
        if contract != expected:
            raise RuntimeError(f"UNSUPPORTED_GRID_CONTRACT:{contract}")
        values = eccodes.codes_get_array(handle, "values")
        rows = []
        for lat, lon in points:
            index, grid_lat, grid_lon = regular_global_quarter_degree_index(lat, lon)
            rows.append({
                "value_c": round(float(values[index]) - 273.15, 4),
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
                "distance_km": None,
            })
        return rows
    finally:
        eccodes.codes_release(handle)


def fetch_field(
    system: str, cycle: datetime, member: int, lead: int,
    points: Sequence[tuple[float, float]], cache: Path,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    url = member_url(system, cycle, member, lead)
    key = hashlib.sha256(url.encode()).hexdigest()
    field_path = cache / f"{key}.grib2"
    meta_path = cache / f"{key}.json"
    cache.mkdir(parents=True, exist_ok=True)
    if field_path.is_file() and meta_path.is_file():
        message = field_path.read_bytes()
        meta = read_json(meta_path)
    else:
        idx = http_bytes(url + ".idx").decode("utf-8", "replace")
        start, end = parse_idx(idx)
        if end is None:
            raise ValueError(f"TMP_MUST_NOT_BE_LAST_RECORD:{url}")
        message = http_bytes(url, byte_range=(start, end))
        meta = {
            "url": url,
            "idx_url": url + ".idx",
            "range_start": start,
            "range_end": end,
            "bytes": len(message),
            "sha256": sha256_bytes(message),
        }
        field_path.write_bytes(message)
        atomic_json(meta_path, meta)
    return nearest_values(message, points), meta


def bucket_index(value: float, buckets: Sequence[Mapping[str, Any]]) -> int | None:
    for index, bucket in enumerate(buckets):
        low, high = bucket.get("low_c"), bucket.get("high_c")
        if (low is None or value >= float(low)) and (high is None or value < float(high)):
            return index
    return None


def distribution(values: Sequence[float], buckets: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts: Counter[int] = Counter()
    outside = 0
    for value in values:
        index = bucket_index(value, buckets)
        if index is None:
            outside += 1
        else:
            counts[index] += 1
    denominator = len(values)
    rows = []
    for index, bucket in enumerate(buckets):
        count = counts[index]
        rows.append({
            **dict(bucket),
            "members": count,
            "probability": round(count / denominator, 8) if denominator else None,
        })
    top = max(rows, key=lambda row: row["members"]) if rows else None
    return {
        "member_count": denominator,
        "outside_bucket_count": outside,
        "buckets": rows,
        "top_bucket": top["label"] if top else None,
        "top_probability": top["probability"] if top else None,
        "mean_c": round(sum(values) / denominator, 4) if denominator else None,
        "min_c": round(min(values), 4) if values else None,
        "max_c": round(max(values), 4) if values else None,
    }


def disagreement(gefs: Mapping[str, Any], aigefs: Mapping[str, Any]) -> dict[str, Any]:
    gp = [row.get("probability") or 0.0 for row in gefs.get("buckets") or []]
    ap = [row.get("probability") or 0.0 for row in aigefs.get("buckets") or []]
    tvd = 0.5 * sum(abs(a - b) for a, b in zip(gp, ap))
    gm, am = gefs.get("mean_c"), aigefs.get("mean_c")
    return {
        "total_variation_distance": round(tvd, 8),
        "top_bucket_agrees": gefs.get("top_bucket") == aigefs.get("top_bucket"),
        "mean_delta_c_gefs_minus_aigefs": round(float(gm) - float(am), 4)
        if gm is not None and am is not None else None,
    }


def compute(request: Mapping[str, Any], station_map: Mapping[str, Any], cache: Path) -> dict[str, Any]:
    if request.get("schema_version") != REQUEST_SCHEMA or request.get("safety") != SAFETY:
        raise ValueError("HGEFS_REQUEST_SAFETY_INVALID")
    started = datetime.now(timezone.utc)
    cycle, probes = choose_common_cycle(started)
    events = [row for row in request.get("events") or [] if isinstance(row, dict)]
    leads = required_leads(events, cycle)
    mapped_stations = sorted({
        row["station"] for row in events if isinstance(row.get("station_mapping"), dict)
    })
    mappings = {row["station"]: row["station_mapping"] for row in events if isinstance(row.get("station_mapping"), dict)}
    points = [(float(mappings[s]["lat"]), float(mappings[s]["lon"])) for s in mapped_stations]
    samples: dict[str, dict[int, dict[str, list[dict[str, Any]]]]] = {
        system: {member: {station: [] for station in mapped_stations} for member in range(31)}
        for system in ("gefs", "aigefs")
    }
    provenance_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    downloaded = 0
    for system in ("gefs", "aigefs"):
        for member in range(31):
            for lead in leads:
                try:
                    values, meta = fetch_field(system, cycle, member, lead, points, cache)
                    downloaded += int(meta["bytes"])
                    provenance_rows.append({
                        "system": system, "member": member, "forecast_lead_hours": lead, **meta
                    })
                    valid = cycle + timedelta(hours=lead)
                    for station, value in zip(mapped_stations, values):
                        samples[system][member][station].append({
                            "valid_at_utc": valid.isoformat(),
                            "forecast_lead_hours": lead,
                            **value,
                        })
                except Exception as error:
                    errors.append({
                        "system": system,
                        "member": member,
                        "forecast_lead_hours": lead,
                        "reason": f"{type(error).__name__}:{error}",
                    })

    event_rows: list[dict[str, Any]] = []
    for event in events:
        mapping = event.get("station_mapping")
        base = {
            "station": event.get("station"), "local_date": event.get("local_date"),
            "event_slug": event.get("event_slug"), "city": event.get("city"),
            "market_unit": "C", "buckets": event.get("buckets") or [],
            "transition_events": event.get("transition_events") or [],
            "station_mapping": mapping,
        }
        if not isinstance(mapping, dict):
            event_rows.append({**base, "status": "UNSUPPORTED", "reason": "STATION_MAPPING_MISSING"})
            continue
        try:
            target_date = date.fromisoformat(str(event["local_date"]))
            local_tz = ZoneInfo(str(mapping["timezone"]))
        except (KeyError, ValueError) as error:
            event_rows.append({**base, "status": "UNSUPPORTED", "reason": f"STATION_IDENTITY_INVALID:{error}"})
            continue
        system_values: dict[str, list[float]] = {}
        member_rows: dict[str, list[dict[str, Any]]] = {}
        for system in ("gefs", "aigefs"):
            daily: list[float] = []
            detailed: list[dict[str, Any]] = []
            for member in range(31):
                valid_samples = [
                    row for row in samples[system][member][event["station"]]
                    if parse_time(row["valid_at_utc"]).astimezone(local_tz).date() == target_date
                ]
                if not valid_samples:
                    continue
                peak = max(valid_samples, key=lambda row: row["value_c"])
                daily.append(float(peak["value_c"]))
                detailed.append({"member": member, "sampled_tmax_c": peak["value_c"], "peak_sample_at_utc": peak["valid_at_utc"], "sample_count": len(valid_samples)})
            system_values[system] = daily
            member_rows[system] = detailed
        gefs = distribution(system_values["gefs"], base["buckets"])
        aigefs = distribution(system_values["aigefs"], base["buckets"])
        hgefs = distribution(system_values["gefs"] + system_values["aigefs"], base["buckets"])
        members_complete = gefs["member_count"] == 31 and aigefs["member_count"] == 31
        window_complete = full_local_day_available(cycle, target_date, local_tz)
        status = "OK" if members_complete and window_complete else "MISSING"
        reason = None
        if not members_complete:
            reason = "INCOMPLETE_31_PLUS_31"
        elif not window_complete:
            reason = "PARTIAL_LOCAL_DAY_FORECAST_WINDOW"
        local_day_start_utc = datetime.combine(
            target_date, datetime.min.time(), tzinfo=local_tz
        ).astimezone(timezone.utc)
        event_rows.append({
            **base,
            "status": status,
            "reason": reason,
            "forecast_cycle_utc": cycle.isoformat(),
            "local_day_start_utc": local_day_start_utc.isoformat(),
            "sampling_window_complete": window_complete,
            "forecast_lead_hours": sorted({
                int(sample["forecast_lead_hours"])
                for system in ("gefs", "aigefs")
                for member in range(31)
                for sample in samples[system][member][event["station"]]
                if parse_time(sample["valid_at_utc"]).astimezone(local_tz).date() == target_date
            }),
            "sampling_method": "maximum_of_6_hourly_instantaneous_2m_temperature_samples_within_station_local_date",
            "sampling_limitations": [
                "AIGEFS member surface products do not publish TMAX; this is not a true daily maximum",
                "station values are nearest 0.25 degree grid points and are not elevation/bias corrected",
                "probabilities are raw member frequencies and are not calibrated",
                "a cycle initialized after local midnight is retained for analysis but marked MISSING",
            ],
            "gefs": {**gefs, "members": member_rows["gefs"]},
            "aigefs": {**aigefs, "members": member_rows["aigefs"]},
            "hgefs": hgefs,
            "disagreement": disagreement(gefs, aigefs),
        })
    completed = datetime.now(timezone.utc)
    source_hash = sha256_bytes(json.dumps(provenance_rows, sort_keys=True, separators=(",", ":")).encode())
    snapshot_id = sha256_bytes(f"{request.get('request_id')}|{cycle.isoformat()}|{source_hash}".encode())
    ok = sum(row.get("status") == "OK" for row in event_rows)
    unsupported = sum(row.get("status") == "UNSUPPORTED" for row in event_rows)
    missing = len(event_rows) - ok - unsupported
    return {
        "schema_version": SCHEMA,
        "activation_boundary_id": BOUNDARY_ID,
        "snapshot_id": snapshot_id,
        "request_id": request.get("request_id"),
        "request_source_generation": request.get("source_generation"),
        "run_started_at_utc": started.replace(microsecond=0).isoformat(),
        "run_completed_at_utc": completed.replace(microsecond=0).isoformat(),
        "forecast_cycle_utc": cycle.isoformat(),
        "model_freshness_hours": round((completed - cycle).total_seconds() / 3600, 3),
        "member_contract": {"gefs": 31, "aigefs": 31, "hgefs": 62},
        "field_contract": {"variable": "TMP", "level": "2 m above ground", "lead_step_hours": 6, "leads_requested": leads},
        "health": {
            "status": "OK" if not missing and not errors else "DEGRADED",
            "events": len(event_rows), "ok": ok, "unsupported": unsupported, "missing": missing,
            "field_errors": len(errors), "downloaded_bytes": downloaded,
            "elapsed_seconds": round((completed - started).total_seconds(), 3),
        },
        "events": event_rows,
        "source_provenance": {
            "provider": "NOAA/NCEP NOMADS",
            "access": "HTTPS .idx inventory plus HTTP byte-range for TMP record only",
            "common_cycle_probes": probes,
            "field_count": len(provenance_rows),
            "field_manifest_sha256": source_hash,
            "fields": provenance_rows,
            "errors": errors,
        },
        "safety": dict(SAFETY),
    }


def publish(snapshot_path: Path, publish_root: Path, ready_path: Path) -> dict[str, Any]:
    snapshot = read_json(snapshot_path)
    if snapshot.get("schema_version") != SCHEMA or snapshot.get("safety") != SAFETY:
        raise ValueError("HGEFS_SNAPSHOT_SAFETY_INVALID")
    generation = f"new-tech-noaa-hgefs-{snapshot['snapshot_id'][:20]}"
    destination = publish_root / "generations" / generation / "snapshot.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    incoming = destination.with_name("snapshot.json.incoming")
    shutil.copy2(snapshot_path, incoming)
    os.replace(incoming, destination)
    manifest = {
        "schema_version": 1, "task": TASK_ID, "status": "ready",
        "shadow_only": True, "decision_influence": False,
        "generation": generation, "snapshot_id": snapshot["snapshot_id"],
        "completed_at_utc": snapshot["run_completed_at_utc"],
        "file": {"remote_path": f"{PUBLISH_RELATIVE_ROOT}/generations/{generation}/snapshot.json", "bytes": destination.stat().st_size, "sha256": sha256_file(destination)},
    }
    atomic_json(ready_path, manifest)
    generations = sorted((publish_root / "generations").iterdir(), reverse=True)
    for old in generations[16:]:
        if old.is_dir():
            shutil.rmtree(old)
    return manifest


def _run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, capture_output=True, check=True, timeout=timeout)


def pull(host: str, user: str, key: Path, known_hosts: Path, output_root: Path) -> dict[str, Any]:
    options = ["-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known_hosts}"]
    target = f"{user}@{host}"
    raw = _run(["ssh", *options, target, "cat", "/srv/weather-compute/ready/new_tech_noaa_hgefs_v1.json"], 30).stdout
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.get("task") != TASK_ID or manifest.get("shadow_only") is not True or manifest.get("decision_influence") is not False:
        raise ValueError("HGEFS_REMOTE_MANIFEST_INVALID")
    generation = str(manifest.get("generation") or "")
    if not generation.startswith("new-tech-noaa-hgefs-") or "/" in generation:
        raise ValueError("HGEFS_REMOTE_GENERATION_INVALID")
    row = manifest.get("file") or {}
    expected = f"{PUBLISH_RELATIVE_ROOT}/generations/{generation}/snapshot.json"
    if row.get("remote_path") != expected or PurePosixPath(expected).is_absolute() or ".." in PurePosixPath(expected).parts:
        raise ValueError("HGEFS_REMOTE_PATH_INVALID")
    destination = output_root / "generations" / generation / "snapshot.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hgefs-pull-", dir=output_root) as temporary:
        staged = Path(temporary) / "snapshot.json"
        _run(["scp", "-q", *options, f"{target}:/srv/weather-compute/app/{expected}", str(staged)], 120)
        if staged.stat().st_size != int(row["bytes"]) or sha256_file(staged) != row["sha256"]:
            raise ValueError("HGEFS_REMOTE_CHECKSUM_MISMATCH")
        snapshot = read_json(staged)
        if snapshot.get("schema_version") != SCHEMA or snapshot.get("safety") != SAFETY:
            raise ValueError("HGEFS_REMOTE_SNAPSHOT_INVALID")
        incoming = destination.with_name("snapshot.json.incoming")
        shutil.copy2(staged, incoming)
        os.replace(incoming, destination)
    latest = output_root / "latest.json"
    atomic_json(latest, snapshot)
    status = {"schema_version": 1, "status": "ok", "generation": generation, "snapshot_id": snapshot["snapshot_id"], "synced_at_utc": utc_now(), "safety": dict(SAFETY)}
    atomic_json(output_root / "sync_status.json", status)
    return status


def compact_distribution(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    return {key: item for key, item in value.items() if key != "members"}


def attach(cards: Sequence[Mapping[str, Any]], snapshots: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    links: list[dict[str, Any]] = []
    for card in cards:
        station = str(card.get("station") or card.get("icao") or "").upper()
        local_date = str(card.get("local_date") or "")
        decision = parse_time(card.get("decision_at_utc") or (card.get("causal_timing") or {}).get("decision_at_utc") or card.get("observer_recorded_at_utc"))
        candidates = []
        for snapshot in snapshots:
            completed = parse_time(snapshot.get("run_completed_at_utc"))
            if decision is None or completed is None or completed > decision:
                continue
            event = next((row for row in snapshot.get("events") or [] if row.get("station") == station and row.get("local_date") == local_date), None)
            if event is not None:
                candidates.append((completed, snapshot, event))
        if not candidates:
            links.append({"transition_event_id": card.get("transition_event_id"), "canary_card_id": card.get("canary_card_id"), "station": station, "local_date": local_date, "status": "MISSING", "reason": "NO_CAUSAL_PRE_CARD_HGEFS_SNAPSHOT"})
            continue
        _, snapshot, event = max(candidates, key=lambda row: row[0])
        links.append({
            "transition_event_id": card.get("transition_event_id"), "canary_card_id": card.get("canary_card_id"),
            "station": station, "local_date": local_date, "status": event.get("status"),
            "snapshot_id": snapshot.get("snapshot_id"), "forecast_cycle_utc": snapshot.get("forecast_cycle_utc"),
            "snapshot_completed_at_utc": snapshot.get("run_completed_at_utc"),
            "gefs": compact_distribution(event.get("gefs")),
            "aigefs": compact_distribution(event.get("aigefs")),
            "hgefs": compact_distribution(event.get("hgefs")),
            "disagreement": event.get("disagreement"), "decision_influence": False,
        })
    counts = Counter(str(row.get("status")) for row in links)
    return {"schema_version": "hgefs_shadow_card_links_v1", "generated_at_utc": utc_now(), "activation_boundary_id": BOUNDARY_ID, "links": links, "health": {"cards": len(links), "status_counts": dict(counts)}, "safety": dict(SAFETY)}


def command_request(args: argparse.Namespace) -> None:
    payload = build_request(read_json(args.ladder), read_json(args.stations), load_cards(args.cards))
    atomic_json(args.output, payload)
    if args.push_host:
        ssh_options = [
            "-i", str(args.push_key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
            "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={args.push_known_hosts}",
        ]
        target = f"{args.push_user}@{args.push_host}"
        incoming = str(args.push_path) + ".incoming"
        subprocess.run(["scp", "-q", *ssh_options, str(args.output), f"{target}:{incoming}"], check=True)
        subprocess.run(["ssh", *ssh_options, target, "mv", incoming, str(args.push_path)], check=True)
    print(json.dumps({"request_id": payload["request_id"], "events": payload["event_count"], "mapped": payload["mapped_event_count"]}, sort_keys=True))


def command_compute(args: argparse.Namespace) -> None:
    payload = compute(read_json(args.request), read_json(args.stations), args.cache)
    atomic_json(args.output, payload)
    if args.publish_root and args.ready:
        publish(args.output, args.publish_root, args.ready)
    print(json.dumps({"snapshot_id": payload["snapshot_id"], **payload["health"]}, sort_keys=True))


def command_attach(args: argparse.Namespace) -> None:
    snapshots = []
    for path in sorted(args.snapshots.glob("*/snapshot.json")):
        try:
            snapshots.append(read_json(path))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    payload = attach(load_cards(args.cards), snapshots)
    atomic_json(args.output, payload)
    print(json.dumps(payload["health"], sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    request = sub.add_parser("request")
    request.add_argument("--ladder", type=Path, required=True); request.add_argument("--cards", type=Path, required=True); request.add_argument("--stations", type=Path, required=True); request.add_argument("--output", type=Path, required=True)
    request.add_argument("--push-host"); request.add_argument("--push-user"); request.add_argument("--push-key", type=Path); request.add_argument("--push-known-hosts", type=Path); request.add_argument("--push-path", type=PurePosixPath)
    request.set_defaults(func=command_request)
    compute_parser = sub.add_parser("compute")
    compute_parser.add_argument("--request", type=Path, required=True); compute_parser.add_argument("--stations", type=Path, required=True); compute_parser.add_argument("--cache", type=Path, required=True); compute_parser.add_argument("--output", type=Path, required=True); compute_parser.add_argument("--publish-root", type=Path); compute_parser.add_argument("--ready", type=Path); compute_parser.set_defaults(func=command_compute)
    pull_parser = sub.add_parser("pull")
    pull_parser.add_argument("--host", required=True); pull_parser.add_argument("--user", required=True); pull_parser.add_argument("--key", type=Path, required=True); pull_parser.add_argument("--known-hosts", type=Path, required=True); pull_parser.add_argument("--output-root", type=Path, required=True)
    pull_parser.set_defaults(func=lambda a: print(json.dumps(pull(a.host, a.user, a.key, a.known_hosts, a.output_root), sort_keys=True)))
    attach_parser = sub.add_parser("attach")
    attach_parser.add_argument("--cards", type=Path, required=True); attach_parser.add_argument("--snapshots", type=Path, required=True); attach_parser.add_argument("--output", type=Path, required=True); attach_parser.set_defaults(func=command_attach)
    args = parser.parse_args(); args.func(args); return 0


if __name__ == "__main__":
    raise SystemExit(main())
