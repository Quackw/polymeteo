from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from math import inf
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from eccodes import codes_get_array, codes_grib_new_from_file, codes_release


REPO_ROOT = Path(__file__).resolve().parents[1]

import sys

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.project_ecmwf_ai_benchmark import CACHE_PATH, load_station_metadata


DEFAULT_RUN_DATES = ["20260419", "20260420", "20260421"]
RUN_CYCLE = "00z"
SINGLE_STEPS = [0, 6, 12, 18, 24]
ENS_STEPS = [0, 6, 12, 18, 24]
_ens_members_env = str(os.environ.get("ECMWF_AIFS_ENS_MEMBERS") or "all").strip()
if _ens_members_env.lower() in {"all", "*", "full"}:
    ENS_SAMPLED_MEMBERS = [str(index) for index in range(1, 51)]
else:
    ENS_SAMPLED_MEMBERS = sorted(
        {
            item.strip()
            for item in _ens_members_env.split(",")
            if item.strip()
        },
        key=lambda value: int(value),
    )
ENS_EXPECTED_MEMBER_COUNT = 51


def parse_run_dates() -> List[str]:
    run_dates_env = str(os.environ.get("ECMWF_AIFS_RUN_DATES") or "").strip()
    if run_dates_env:
        return sorted(
            {
                item.strip()
                for item in run_dates_env.split(",")
                if item.strip()
            }
        )
    return list(DEFAULT_RUN_DATES)


def load_existing_cache(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def build_seen_keys(records: Sequence[Dict], *, member_field: Optional[str] = None) -> Set[Tuple]:
    seen: Set[Tuple] = set()
    for record in records:
        base = (
            str(record.get("run_date") or ""),
            int(record.get("step_hours") or 0),
        )
        if member_field is None:
            seen.add(base)
        else:
            seen.add(base + (str(record.get(member_field) or ""),))
    return seen


def write_cache_snapshot(
    cache_path: Path,
    *,
    stations: Dict[str, Dict[str, object]],
    run_dates: Sequence[str],
    available_run_dates: Set[str],
    single_records: Sequence[Dict],
    ens_cf_records: Sequence[Dict],
    ens_pf_records: Sequence[Dict],
    missing_items: Sequence[Dict[str, object]],
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "run_dates": sorted(available_run_dates),
                "requested_run_dates": list(run_dates),
                "run_cycle": RUN_CYCLE,
                "stations": stations,
                "ens_sampled_members": ENS_SAMPLED_MEMBERS,
                "ens_expected_member_count": ENS_EXPECTED_MEMBER_COUNT,
                "missing_items": list(missing_items),
                "single_records": list(single_records),
                "ens_cf_records": list(ens_cf_records),
                "ens_pf_records": list(ens_pf_records),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def fetch_text(url: str) -> str:
    return urlopen(url, timeout=60).read().decode("utf-8")


def fetch_bytes_range(url: str, offset: int, length: int) -> bytes:
    req = Request(url, headers={"Range": f"bytes={offset}-{offset + length - 1}"})
    return urlopen(req, timeout=120).read()


def parse_index_json_lines(text: str) -> List[Dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def aifs_single_index_url(run_date: str, step: int) -> str:
    return (
        f"https://data.ecmwf.int/forecasts/{run_date}/{RUN_CYCLE}/aifs-single/0p25/oper/"
        f"{run_date}000000-{step}h-oper-fc.index"
    )


def aifs_single_grib_url(run_date: str, step: int) -> str:
    return (
        f"https://data.ecmwf.int/forecasts/{run_date}/{RUN_CYCLE}/aifs-single/0p25/oper/"
        f"{run_date}000000-{step}h-oper-fc.grib2"
    )


def aifs_ens_index_url(run_date: str, step: int, stream_type: str) -> str:
    return (
        f"https://data.ecmwf.int/forecasts/{run_date}/{RUN_CYCLE}/aifs-ens/0p25/enfo/"
        f"{run_date}000000-{step}h-enfo-{stream_type}.index"
    )


def aifs_ens_grib_url(run_date: str, step: int, stream_type: str) -> str:
    return (
        f"https://data.ecmwf.int/forecasts/{run_date}/{RUN_CYCLE}/aifs-ens/0p25/enfo/"
        f"{run_date}000000-{step}h-enfo-{stream_type}.grib2"
    )


def record_valid_time_utc(run_date: str, step: int) -> str:
    run_dt = datetime.strptime(run_date + "0000", "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
    return (run_dt + timedelta(hours=step)).isoformat()


def compute_nearest_indices(lats, lons, stations: Dict[str, Dict[str, object]]) -> Dict[str, int]:
    result: Dict[str, int] = {}
    for icao, meta in stations.items():
        target_lat = float(meta["lat"])
        target_lon = float(meta["lon"])
        best_idx = 0
        best_dist = inf
        for idx, (lat, lon) in enumerate(zip(lats, lons)):
            dist = (lat - target_lat) ** 2 + (lon - target_lon) ** 2
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        result[icao] = best_idx
    return result


def decode_station_values(raw: bytes, stations: Dict[str, Dict[str, object]], nearest_indices: Optional[Dict[str, int]]) -> Dict[str, object]:
    tmp_path = Path("/tmp/ecmwf_ai_message.grib2")
    tmp_path.write_bytes(raw)
    with tmp_path.open("rb") as handle:
        gid = codes_grib_new_from_file(handle)
        lats = codes_get_array(gid, "latitudes") if nearest_indices is None else None
        lons = codes_get_array(gid, "longitudes") if nearest_indices is None else None
        values = codes_get_array(gid, "values")
        if nearest_indices is None:
            assert lats is not None and lons is not None
            nearest_indices = compute_nearest_indices(lats, lons, stations)
        station_values = {
            icao: round(float(values[idx]) - 273.15, 2)
            for icao, idx in nearest_indices.items()
        }
        codes_release(gid)
    return {
        "station_values_c": station_values,
        "nearest_indices": nearest_indices,
    }


def find_single_record(index_rows: Sequence[Dict]) -> Optional[Dict]:
    for row in index_rows:
        if row.get("param") == "2t" and row.get("levtype") == "sfc":
            return row
    return None


def find_control_record(index_rows: Sequence[Dict]) -> Optional[Dict]:
    for row in index_rows:
        if row.get("param") == "2t" and row.get("levtype") == "sfc":
            return row
    return None


def find_perturbed_records(index_rows: Sequence[Dict]) -> List[Dict]:
    wanted = set(ENS_SAMPLED_MEMBERS)
    rows = [
        row
        for row in index_rows
        if row.get("param") == "2t" and row.get("levtype") == "sfc" and str(row.get("number")) in wanted
    ]
    rows.sort(key=lambda item: int(str(item.get("number"))))
    return rows


def main() -> None:
    run_dates = parse_run_dates()
    stations = load_station_metadata(REPO_ROOT)
    cache_path = REPO_ROOT / CACHE_PATH
    existing_cache = load_existing_cache(cache_path)
    nearest_indices: Optional[Dict[str, int]] = None
    single_records: List[Dict] = list(existing_cache.get("single_records") or [])
    ens_cf_records: List[Dict] = list(existing_cache.get("ens_cf_records") or [])
    ens_pf_records: List[Dict] = list(existing_cache.get("ens_pf_records") or [])
    missing_items: List[Dict[str, object]] = list(existing_cache.get("missing_items") or [])

    single_seen = build_seen_keys(single_records)
    ens_cf_seen = build_seen_keys(ens_cf_records)
    ens_pf_seen = build_seen_keys(ens_pf_records, member_field="member")
    available_run_dates = set(existing_cache.get("run_dates") or [])

    for run_date in run_dates:
        for step in SINGLE_STEPS:
            if (run_date, step) in single_seen:
                available_run_dates.add(run_date)
                continue
            try:
                single_index = parse_index_json_lines(fetch_text(aifs_single_index_url(run_date, step)))
            except (HTTPError, URLError) as exc:
                missing_items.append({"model": "aifs-single", "run_date": run_date, "step": step, "kind": "index", "error": str(exc)})
                continue
            record = find_single_record(single_index)
            if not record:
                continue
            try:
                raw = fetch_bytes_range(
                    aifs_single_grib_url(run_date, step),
                    int(record["_offset"]),
                    int(record["_length"]),
                )
            except (HTTPError, URLError) as exc:
                missing_items.append({"model": "aifs-single", "run_date": run_date, "step": step, "kind": "range", "error": str(exc)})
                continue
            decoded = decode_station_values(raw, stations, nearest_indices)
            nearest_indices = decoded["nearest_indices"]
            available_run_dates.add(run_date)
            single_records.append(
                {
                    "model": "aifs-single",
                    "run_date": run_date,
                    "run_cycle": RUN_CYCLE,
                    "step_hours": step,
                    "run_time_utc": datetime.strptime(run_date + "0000", "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat(),
                    "valid_time_utc": record_valid_time_utc(run_date, step),
                    "station_values_c": decoded["station_values_c"],
                }
            )
            single_seen.add((run_date, step))

        for step in ENS_STEPS:
            if (run_date, step) not in ens_cf_seen:
                try:
                    control_index = parse_index_json_lines(fetch_text(aifs_ens_index_url(run_date, step, "cf")))
                except (HTTPError, URLError) as exc:
                    missing_items.append({"model": "aifs-ens-cf", "run_date": run_date, "step": step, "kind": "index", "error": str(exc)})
                    control_index = []
                control_record = find_control_record(control_index)
                if control_record:
                    try:
                        raw = fetch_bytes_range(
                            aifs_ens_grib_url(run_date, step, "cf"),
                            int(control_record["_offset"]),
                            int(control_record["_length"]),
                        )
                    except (HTTPError, URLError) as exc:
                        missing_items.append({"model": "aifs-ens-cf", "run_date": run_date, "step": step, "kind": "range", "error": str(exc)})
                        raw = None
                    if raw is not None:
                        decoded = decode_station_values(raw, stations, nearest_indices)
                        nearest_indices = decoded["nearest_indices"]
                        available_run_dates.add(run_date)
                        ens_cf_records.append(
                            {
                                "model": "aifs-ens-cf",
                                "run_date": run_date,
                                "run_cycle": RUN_CYCLE,
                                "step_hours": step,
                                "run_time_utc": datetime.strptime(run_date + "0000", "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat(),
                                "valid_time_utc": record_valid_time_utc(run_date, step),
                                "station_values_c": decoded["station_values_c"],
                            }
                        )
                        ens_cf_seen.add((run_date, step))

            try:
                pf_index = parse_index_json_lines(fetch_text(aifs_ens_index_url(run_date, step, "pf")))
            except (HTTPError, URLError) as exc:
                missing_items.append({"model": "aifs-ens-pf", "run_date": run_date, "step": step, "kind": "index", "error": str(exc)})
                pf_index = []
            pf_records = find_perturbed_records(pf_index)
            for pf_record in pf_records:
                member = str(pf_record.get("number") or "")
                if (run_date, step, member) in ens_pf_seen:
                    available_run_dates.add(run_date)
                    continue
                try:
                    raw = fetch_bytes_range(
                        aifs_ens_grib_url(run_date, step, "pf"),
                        int(pf_record["_offset"]),
                        int(pf_record["_length"]),
                    )
                except (HTTPError, URLError) as exc:
                    missing_items.append({"model": "aifs-ens-pf", "run_date": run_date, "step": step, "kind": f"member:{pf_record.get('number')}", "error": str(exc)})
                    continue
                decoded = decode_station_values(raw, stations, nearest_indices)
                nearest_indices = decoded["nearest_indices"]
                available_run_dates.add(run_date)
                ens_pf_records.append(
                    {
                        "model": "aifs-ens-pf",
                        "run_date": run_date,
                        "run_cycle": RUN_CYCLE,
                        "step_hours": step,
                        "member": member,
                        "run_time_utc": datetime.strptime(run_date + "0000", "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat(),
                        "valid_time_utc": record_valid_time_utc(run_date, step),
                        "station_values_c": decoded["station_values_c"],
                    }
                )
                ens_pf_seen.add((run_date, step, member))

        write_cache_snapshot(
            cache_path,
            stations=stations,
            run_dates=run_dates,
            available_run_dates=available_run_dates,
            single_records=single_records,
            ens_cf_records=ens_cf_records,
            ens_pf_records=ens_pf_records,
            missing_items=missing_items,
        )

    write_cache_snapshot(
        cache_path,
        stations=stations,
        run_dates=run_dates,
        available_run_dates=available_run_dates,
        single_records=single_records,
        ens_cf_records=ens_cf_records,
        ens_pf_records=ens_pf_records,
        missing_items=missing_items,
    )
    print(cache_path)


if __name__ == "__main__":
    main()
