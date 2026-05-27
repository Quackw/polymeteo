from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Istanbul LTFM free ensemble source exploration.

Report-only exploration layer. It fetches public/free ensemble evidence, writes
analysis artifacts, and never changes runtime truth, thresholds, Telegram
routing, settlement contracts, alerts, or trading automation.
"""

import argparse
import csv
import io
import json
import math
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR

RUN_DATE = "2026-04-27"
RUN_DATE_COMPACT = "20260427"
LTFM_LAT = 40.9769
LTFM_LON = 28.8146
LTFM_TZ_NAME = "Europe/Istanbul"
TMAX_HOUR_LOCAL = 15
OUT_DIR = BASE_DIR / "reports" / "ensemble" / "free_sources"
OPENMETEO_RAW_PATH = OUT_DIR / f"openmeteo_mean_ltfn_{RUN_DATE}.json"
OPENMETEO_STATS_PATH = OUT_DIR / f"openmeteo_stats_ltfn_{RUN_DATE}.md"
OPENMETEO_MEMBER_CSV_PATH = OUT_DIR / f"openmeteo_member_stats_ltfn_{RUN_DATE}.csv"
GEFS_RAW_PATH = OUT_DIR / f"gefs_raw_ltfn_{RUN_DATE}.csv"
GEFS_STATS_PATH = OUT_DIR / f"gefs_stats_ltfn_{RUN_DATE}.md"
GRIBSTREAM_RAW_PATH = OUT_DIR / f"gribstream_aifs_ltfn_{RUN_DATE}.json"
GRIBSTREAM_STATS_PATH = OUT_DIR / f"gribstream_aifs_stats_ltfn_{RUN_DATE}.md"
ECMWF_RAW_PATH = OUT_DIR / f"ecmwf_aws_raw_ltfn_{RUN_DATE}.csv"
ECMWF_STATS_PATH = OUT_DIR / f"ecmwf_aws_stats_ltfn_{RUN_DATE}.md"
COMPARISON_PATH = OUT_DIR / f"free_sources_comparison_ltfn_{RUN_DATE}.md"
VERDICT_PATH = OUT_DIR / f"trading_verdict_{RUN_DATE}.md"

HTTP_USER_AGENT = "Polymeteo-EnsembleScout/1.0"
NOAA_BUCKET_URL = "https://noaa-gefs-pds.s3.amazonaws.com"
ECMWF_BUCKET_URL = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
OPENMETEO_ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"

OPENMETEO_MODELS = {
    "openmeteo_gfs_seamless": "gfs_seamless",
    "openmeteo_ecmwf_ifs025_ensemble": "ecmwf_ifs025_ensemble",
    "openmeteo_ecmwf_aifs025_ensemble": "ecmwf_aifs025_ensemble",
}

GEFS_MEMBERS = ["gec00"] + [f"gep{idx:02d}" for idx in range(1, 31)]
TMAX_STEPS_FROM_00Z = [12 + 24 * day for day in range(10)]
ECMWF_TMAX_STEPS_FROM_00Z = [12 + 24 * day for day in range(10)]
GRIB_DEP_DIR = Path("/tmp/ensemble_grib_deps")


def load_local_env_file(base: Path = BASE_DIR) -> None:
    path = base / ".env"
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


@dataclass
class SourceStatus:
    source: str
    status: str
    rows: int
    message: str


def main() -> None:
    load_local_env_file()
    parser = argparse.ArgumentParser(description="Explore free ensemble sources for Istanbul LTFM.")
    parser.add_argument("--skip-gefs", action="store_true", help="Skip NOAA GEFS raw GRIB fetch.")
    parser.add_argument("--skip-ecmwf", action="store_true", help="Skip ECMWF AWS raw GRIB fetch.")
    parser.add_argument(
        "--ecmwf-days",
        type=int,
        default=3,
        help="How many Tmax-hour days to sample from ECMWF AWS raw AIFS ENS.",
    )
    parser.add_argument(
        "--gefs-days",
        type=int,
        default=10,
        help="How many Tmax-hour days to sample from NOAA GEFS.",
    )
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    statuses: List[SourceStatus] = []

    openmeteo_payloads, openmeteo_stats = collect_openmeteo()
    statuses.append(
        SourceStatus(
            "Open-Meteo ensemble",
            "OK" if openmeteo_stats else "BLOCKED",
            len(openmeteo_stats),
            "Corrected model names used: gfs_seamless, ecmwf_ifs025_ensemble, ecmwf_aifs025_ensemble.",
        )
    )

    gefs_rows: List[Dict[str, Any]] = []
    gefs_stats: List[Dict[str, Any]] = []
    if args.skip_gefs:
        write_csv(GEFS_RAW_PATH, [], gefs_fieldnames())
        write_text(GEFS_STATS_PATH, render_blocked_stats("NOAA GEFS raw", "Skipped by --skip-gefs."))
        statuses.append(SourceStatus("NOAA GEFS raw", "SKIPPED", 0, "Skipped by operator flag."))
    else:
        gefs_rows, gefs_stats, gefs_status = collect_gefs_raw(max_days=args.gefs_days)
        statuses.append(gefs_status)

    gribstream_stats, gribstream_status = collect_gribstream_aifs()
    statuses.append(gribstream_status)

    ecmwf_rows: List[Dict[str, Any]] = []
    ecmwf_stats: List[Dict[str, Any]] = []
    if args.skip_ecmwf:
        write_csv(ECMWF_RAW_PATH, [], ecmwf_fieldnames())
        write_text(ECMWF_STATS_PATH, render_blocked_stats("ECMWF AWS raw", "Skipped by --skip-ecmwf."))
        statuses.append(SourceStatus("ECMWF AWS raw", "SKIPPED", 0, "Skipped by operator flag."))
    else:
        ecmwf_rows, ecmwf_stats, ecmwf_status = collect_ecmwf_aifs_aws(max_days=args.ecmwf_days)
        statuses.append(ecmwf_status)

    write_comparison(openmeteo_stats, gefs_stats, ecmwf_stats, statuses, gribstream_stats)
    write_verdict(openmeteo_stats, gefs_stats, ecmwf_stats, statuses, gribstream_stats)


def collect_openmeteo() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    payloads: Dict[str, Any] = {
        "station": "LTFM",
        "coordinates": {"latitude": LTFM_LAT, "longitude": LTFM_LON},
        "run_date": RUN_DATE,
        "timezone": LTFM_TZ_NAME,
        "note": (
            "The model name in the operator brief, gfs_seamless_eps, was rejected by "
            "Open-Meteo. This artifact uses the currently accepted ensemble names."
        ),
        "sources": {},
    }
    stats: List[Dict[str, Any]] = []
    for label, model in OPENMETEO_MODELS.items():
        params = {
            "latitude": str(LTFM_LAT),
            "longitude": str(LTFM_LON),
            "hourly": "temperature_2m,temperature_2m_spread",
            "models": model,
            "forecast_days": "10",
            "timezone": LTFM_TZ_NAME,
        }
        url = OPENMETEO_ENSEMBLE_URL + "?" + urllib.parse.urlencode(params)
        payload: Dict[str, Any]
        try:
            payload = read_json_url(url)
        except Exception as exc:
            payload = {"error": str(exc), "url": url}
        payloads["sources"][label] = payload
        source_stats = tmax_hour_stats_from_openmeteo_payload(label, model, payload)
        stats.extend(source_stats)

    write_json(OPENMETEO_RAW_PATH, payloads)
    write_csv(OPENMETEO_MEMBER_CSV_PATH, stats, stats_fieldnames())
    write_text(OPENMETEO_STATS_PATH, render_openmeteo_stats(stats))
    return payloads, stats


def tmax_hour_stats_from_openmeteo_payload(label: str, model: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    spread_values = hourly.get(f"temperature_2m_spread_{model}")
    if not isinstance(spread_values, list):
        spread_values = hourly.get("temperature_2m_spread")
    member_keys = sorted(
        key
        for key in hourly.keys()
        if key.startswith(f"temperature_2m_{model}_member")
        or key.startswith("temperature_2m_member")
    )
    mean_key = f"temperature_2m_{model}"
    if mean_key not in hourly and "temperature_2m" in hourly:
        mean_key = "temperature_2m"
    rows: List[Dict[str, Any]] = []
    for idx, time_text in enumerate(times):
        parsed = parse_openmeteo_local_time(time_text)
        if not parsed or parsed.hour != TMAX_HOUR_LOCAL:
            continue
        member_values = []
        for key in member_keys:
            values = hourly.get(key)
            if isinstance(values, list) and idx < len(values):
                value = safe_float(values[idx])
                if value is not None:
                    member_values.append(value)
        spread = None
        if isinstance(spread_values, list) and idx < len(spread_values):
            spread = safe_float(spread_values[idx])
        if spread is None and len(member_values) >= 2:
            spread = pstdev(member_values)
        mean_value = None
        mean_values = hourly.get(mean_key)
        if isinstance(mean_values, list) and idx < len(mean_values):
            mean_value = safe_float(mean_values[idx])
        if mean_value is None and member_values:
            mean_value = mean(member_values)
        rows.append(
            stat_row(
                source=label,
                run_date=RUN_DATE,
                run_cycle="openmeteo_latest",
                forecast_hour="",
                valid_time_utc="",
                valid_date_local=parsed.date().isoformat(),
                valid_hour_local=parsed.strftime("%H:%M"),
                values=member_values,
                mean_value=mean_value,
                spread_override=spread,
                member_count_override=len(member_values) if member_values else "",
                status="OK" if mean_value is not None or member_values else "NO_MEMBER_VALUES",
                grid_lat="",
                grid_lon="",
            )
        )
    return rows


def collect_gefs_raw(max_days: int = 10) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], SourceStatus]:
    ensure_grib_path()
    run_date, cycle = find_latest_gefs_run()
    steps = tmax_steps_for_cycle(run_date, cycle, max_days=max_days)
    rows: List[Dict[str, Any]] = []
    stats: List[Dict[str, Any]] = []
    for step in steps:
        mean_row = gefs_product_temperature_row(run_date, cycle, "geavg", step)
        spread_row = gefs_product_temperature_row(run_date, cycle, "gespr", step)
        rows.extend([mean_row, spread_row])
        mean_value = safe_float(mean_row.get("temp_c"))
        spread_value = safe_float(spread_row.get("temp_c"))
        if mean_value is not None and spread_value is not None:
            valid_utc = datetime.strptime(run_date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc) + timedelta(hours=step)
            valid_local = valid_utc + timedelta(hours=3)
            stats.append(
                stat_row(
                    source="noaa_gefs_raw",
                    run_date=run_date,
                    run_cycle=cycle,
                    forecast_hour=step,
                    valid_time_utc=valid_utc.isoformat().replace("+00:00", "Z"),
                    valid_date_local=valid_local.date().isoformat(),
                    valid_hour_local=valid_local.strftime("%H:%M"),
                    values=[],
                    mean_value=mean_value,
                    spread_override=spread_value,
                    member_count_override="31 mean/spread product",
                    status="OK",
                    grid_lat=mean_row.get("grid_lat") or spread_row.get("grid_lat") or "",
                    grid_lon=mean_row.get("grid_lon") or spread_row.get("grid_lon") or "",
                )
            )
    # Keep one raw-member probe in the artifact. Full 31x10 serial member parsing
    # is intentionally not done here because each member requires a separate
    # GRIB open. The geavg/gespr public products are the fast trading-spread
    # signal; the probe proves raw-member byte-ranges work.
    if steps:
        rows.append(gefs_member_temperature_row(run_date, cycle, "gec00", steps[0]))
    write_csv(GEFS_RAW_PATH, rows, gefs_fieldnames())
    write_text(GEFS_STATS_PATH, render_gefs_stats(run_date, cycle, rows, stats))
    ok_rows = [row for row in rows if row.get("status") == "OK"]
    status = "OK_MEAN_SPREAD" if len(stats) == len(steps) else "PARTIAL"
    return rows, stats, SourceStatus("NOAA GEFS raw", status, len(ok_rows), f"Run {run_date}/{cycle}z; geavg/gespr rows parsed for {len(stats)}/{len(steps)} days; one control-member probe included.")


def find_latest_gefs_run() -> Tuple[str, str]:
    base = date.fromisoformat(RUN_DATE)
    candidates: List[Tuple[str, str]] = []
    for day_delta in (0, -1):
        day = base + timedelta(days=day_delta)
        for cycle in ("18", "12", "06", "00"):
            candidates.append((day.strftime("%Y%m%d"), cycle))
    for run_date, cycle in candidates:
        key = f"gefs.{run_date}/{cycle}/atmos/pgrb2ap5/gec00.t{cycle}z.pgrb2a.0p50.f{TMAX_STEPS_FROM_00Z[-1]:03d}"
        if s3_key_exists(NOAA_BUCKET_URL, key):
            return run_date, cycle
    return RUN_DATE_COMPACT, "00"


def tmax_steps_for_cycle(run_date: str, cycle: str, max_days: int = 10) -> List[int]:
    run_dt = datetime.strptime(run_date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)
    steps: List[int] = []
    target_utc_hour = TMAX_HOUR_LOCAL - 3
    day_offset = 0
    while len(steps) < max_days and day_offset < max_days + 2:
        target_dt = datetime.combine(
            run_dt.date() + timedelta(days=day_offset),
            datetime.min.time(),
            tzinfo=timezone.utc,
        ) + timedelta(hours=target_utc_hour)
        if target_dt > run_dt:
            steps.append(int((target_dt - run_dt).total_seconds() // 3600))
        day_offset += 1
    return steps


def gefs_member_temperature_row(run_date: str, cycle: str, member: str, step: int) -> Dict[str, Any]:
    valid_utc = datetime.strptime(run_date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc) + timedelta(hours=step)
    valid_local = valid_utc + timedelta(hours=3)
    key = f"gefs.{run_date}/{cycle}/atmos/pgrb2ap5/{member}.t{cycle}z.pgrb2a.0p50.f{step:03d}"
    base = default_member_row("noaa_gefs_raw", run_date, cycle, member, step, valid_utc, valid_local)
    try:
        idx_text = read_text_url(f"{NOAA_BUCKET_URL}/{key}.idx")
        start, end = grib_range_from_gefs_idx(idx_text, "TMP", "2 m above ground")
        payload = read_binary_range(f"{NOAA_BUCKET_URL}/{key}", start, end)
        temp_c, grid_lat, grid_lon = read_grib_nearest_temperature(payload)
        base.update(
            {
                "temp_c": f"{temp_c:.3f}",
                "grid_lat": f"{grid_lat:.3f}",
                "grid_lon": f"{grid_lon:.3f}",
                "status": "OK",
                "error": "",
            }
        )
    except Exception as exc:
        base.update({"status": "ERROR", "error": str(exc)[:180]})
    return base


def gefs_product_temperature_row(run_date: str, cycle: str, product: str, step: int) -> Dict[str, Any]:
    valid_utc = datetime.strptime(run_date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc) + timedelta(hours=step)
    valid_local = valid_utc + timedelta(hours=3)
    key = f"gefs.{run_date}/{cycle}/atmos/pgrb2ap5/{product}.t{cycle}z.pgrb2a.0p50.f{step:03d}"
    base = default_member_row("noaa_gefs_raw", run_date, cycle, product, step, valid_utc, valid_local)
    try:
        idx_text = read_text_url(f"{NOAA_BUCKET_URL}/{key}.idx")
        start, end = grib_range_from_gefs_idx(idx_text, "TMP", "2 m above ground")
        payload = read_binary_range(f"{NOAA_BUCKET_URL}/{key}", start, end)
        temp_c, grid_lat, grid_lon = read_grib_nearest_temperature(payload)
        base.update(
            {
                "temp_c": f"{temp_c:.3f}",
                "grid_lat": f"{grid_lat:.3f}",
                "grid_lon": f"{grid_lon:.3f}",
                "status": "OK",
                "error": "",
            }
        )
    except Exception as exc:
        base.update({"status": "ERROR", "error": str(exc)[:180]})
    return base


def collect_ecmwf_aifs_aws(max_days: int = 3) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], SourceStatus]:
    ensure_grib_path()
    steps = ECMWF_TMAX_STEPS_FROM_00Z[: max(1, min(max_days, len(ECMWF_TMAX_STEPS_FROM_00Z)))]
    rows: List[Dict[str, Any]] = []
    for step in steps:
        step_rows = ecmwf_aifs_rows_for_step(RUN_DATE_COMPACT, "00", step)
        rows.extend(step_rows)
    write_csv(ECMWF_RAW_PATH, rows, ecmwf_fieldnames())
    stats = stats_from_member_rows("ecmwf_aws_aifs_ens_raw", rows)
    write_text(ECMWF_STATS_PATH, render_ecmwf_stats(rows, stats, max_days))
    ok_rows = [row for row in rows if row.get("status") == "OK"]
    if ok_rows:
        status = "PARTIAL" if max_days < 10 else "OK"
        message = f"AIFS ENS sampled {len(ok_rows)} member-step rows for {max_days} Tmax-hour days."
    else:
        status = "BLOCKED"
        message = "ECMWF AWS index was reachable, but no 2t rows were parsed."
    return rows, stats, SourceStatus("ECMWF AWS raw AIFS ENS", status, len(ok_rows), message)


def ecmwf_aifs_rows_for_step(run_date: str, cycle: str, step: int) -> List[Dict[str, Any]]:
    valid_utc = datetime.strptime(run_date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc) + timedelta(hours=step)
    valid_local = valid_utc + timedelta(hours=3)
    prefix = f"{run_date}/{cycle}z/aifs-ens/0p25/enfo/{run_date}{cycle}0000-{step}h-enfo-pf"
    index_key = f"{prefix}.index"
    grib_key = f"{prefix}.grib2"
    base_rows = [
        default_member_row("ecmwf_aws_aifs_ens_raw", run_date, cycle, str(number), step, valid_utc, valid_local)
        for number in range(1, 51)
    ]
    try:
        index_text = read_text_url(f"{ECMWF_BUCKET_URL}/{index_key}")
        entries = [json.loads(line) for line in index_text.splitlines() if line.strip().startswith("{")]
        by_number = {
            int(entry.get("number")): entry
            for entry in entries
            if entry.get("param") == "2t" and entry.get("levtype") == "sfc" and safe_int(entry.get("number")) is not None
        }
        for row in base_rows:
            number = int(row["member"])
            entry = by_number.get(number)
            if not entry:
                row.update({"status": "MISSING_INDEX_ENTRY", "error": "2t member not found in ECMWF index"})
                continue
            start = int(entry["_offset"])
            end = start + int(entry["_length"]) - 1
            payload = read_binary_range(f"{ECMWF_BUCKET_URL}/{grib_key}", start, end)
            temp_c, grid_lat, grid_lon = read_grib_nearest_temperature(payload)
            row.update(
                {
                    "temp_c": f"{temp_c:.3f}",
                    "grid_lat": f"{grid_lat:.3f}",
                    "grid_lon": f"{grid_lon:.3f}",
                    "status": "OK",
                    "error": "",
                }
            )
    except Exception as exc:
        for row in base_rows:
            row.update({"status": "ERROR", "error": str(exc)[:180]})
    return base_rows


def collect_gribstream_aifs() -> Tuple[List[Dict[str, Any]], SourceStatus]:
    token = os.environ.get("GRIBSTREAM_API_TOKEN")
    if not token:
        write_gribstream_placeholder(token_present=False)
        return (
            [],
            SourceStatus(
                "GribStream AIFS ENS",
                "BLOCKED_TOKEN_REQUIRED",
                0,
                "Free API token is required; no token was present in GRIBSTREAM_API_TOKEN.",
            ),
        )
    times = gribstream_tmax_times()
    payload = {
        "timesList": times,
        "coordinates": [{"lat": LTFM_LAT, "lon": LTFM_LON, "name": "ltfm"}],
        "variables": [{"name": "2t", "level": "sfc", "info": "", "alias": "temp_2m"}],
        "members": list(range(51)),
    }
    try:
        csv_text = post_gribstream_csv("https://gribstream.com/api/v2/aifsenfo/timeseries", payload, token)
        parsed_rows = parse_gribstream_csv(csv_text)
        stats = stats_from_gribstream_rows(parsed_rows)
        write_json(
            GRIBSTREAM_RAW_PATH,
            {
                "source": "GribStream AIFS ENS",
                "station": "LTFM",
                "coordinates": {"latitude": LTFM_LAT, "longitude": LTFM_LON},
                "status": "OK" if stats else "NO_ROWS",
                "request": {**payload, "members": "0..50"},
                "row_count": len(parsed_rows),
                "rows": parsed_rows,
            },
        )
        write_text(GRIBSTREAM_STATS_PATH, render_gribstream_stats(parsed_rows, stats))
        status = "OK" if stats and min(safe_int(row.get("member_count")) or 0 for row in stats) >= 45 else "PARTIAL"
        return stats, SourceStatus("GribStream AIFS ENS", status, len(parsed_rows), f"AIFS ENS members returned for {len(stats)}/{len(times)} requested Tmax-hour timestamps.")
    except Exception as exc:
        write_json(
            GRIBSTREAM_RAW_PATH,
            {
                "source": "GribStream AIFS ENS",
                "station": "LTFM",
                "status": "ERROR",
                "reason": str(exc),
                "request": {**payload, "members": "0..50"},
            },
        )
        write_text(GRIBSTREAM_STATS_PATH, render_blocked_stats("GribStream AIFS ENS", str(exc)))
        return [], SourceStatus("GribStream AIFS ENS", "ERROR", 0, str(exc)[:160])


def write_gribstream_placeholder(token_present: bool) -> None:
    payload = {
        "source": "GribStream AIFS ENS",
        "station": "LTFM",
        "coordinates": {"latitude": LTFM_LAT, "longitude": LTFM_LON},
        "status": "TOKEN_PRESENT_NOT_FETCHED" if token_present else "TOKEN_REQUIRED",
        "reason": (
            "The operator brief requires registering for a free GribStream token. "
            "No token is stored in this workspace/environment, so the source is not guessed."
        ),
        "requested_endpoint": "https://gribstream.com/api/v2/aifsenfo/timeseries",
        "requested_variable": "2t",
    }
    write_json(GRIBSTREAM_RAW_PATH, payload)
    write_text(
        GRIBSTREAM_STATS_PATH,
        "\n".join(
            [
                "# GribStream AIFS ENS Stats — Istanbul LTFM",
                "",
                "- Status: `TOKEN_REQUIRED`." if not token_present else "- Status: `TOKEN_PRESENT_NOT_FETCHED`.",
                "- Data rows: `0`.",
                "- Decision: keep blocked until a free token is supplied and quota is known.",
                "- No synthetic AIFS spread was created.",
            ]
        ),
    )


def gribstream_tmax_times() -> List[str]:
    base = date.fromisoformat(RUN_DATE)
    return [
        datetime.combine(base + timedelta(days=day), datetime.min.time(), tzinfo=timezone.utc)
        .replace(hour=TMAX_HOUR_LOCAL - 3)
        .isoformat()
        .replace("+00:00", "Z")
        for day in range(10)
    ]


def post_gribstream_csv(url: str, payload: Dict[str, Any], token: str) -> str:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/csv",
            "User-Agent": HTTP_USER_AGENT,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        text = response.read().decode("utf-8", errors="replace")
        if response.status >= 400:
            raise RuntimeError(f"HTTP {response.status}: {text[:300]}")
        return text


def parse_gribstream_csv(csv_text: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        kelvin = safe_float(row.get("temp_2m"))
        temp_c = kelvin - 273.15 if kelvin is not None and kelvin > 150 else kelvin
        rows.append(
            {
                "forecasted_at": row.get("forecasted_at") or "",
                "forecasted_time": row.get("forecasted_time") or "",
                "lat": row.get("lat") or "",
                "lon": row.get("lon") or "",
                "name": row.get("name") or "",
                "member": row.get("member") or "",
                "temp_c": fmt(temp_c, 3),
            }
        )
    return rows


def stats_from_gribstream_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        time_text = str(row.get("forecasted_time") or "")
        if not time_text:
            continue
        grouped.setdefault(time_text, []).append(row)
    stats: List[Dict[str, Any]] = []
    for time_text, group in sorted(grouped.items()):
        values = [value for row in group for value in [safe_float(row.get("temp_c"))] if value is not None]
        if not values:
            continue
        try:
            valid_utc = datetime.fromisoformat(time_text.replace("Z", "+00:00"))
        except ValueError:
            valid_utc = datetime.fromisoformat(time_text)
        valid_local = valid_utc.astimezone(timezone.utc) + timedelta(hours=3)
        run_cycle = ""
        if group and group[0].get("forecasted_at"):
            run_cycle = str(group[0]["forecasted_at"])[11:13]
        stats.append(
            stat_row(
                source="gribstream_aifs_ens",
                run_date=str(group[0].get("forecasted_at") or RUN_DATE),
                run_cycle=run_cycle,
                forecast_hour="shortest",
                valid_time_utc=valid_utc.isoformat().replace("+00:00", "Z"),
                valid_date_local=valid_local.date().isoformat(),
                valid_hour_local=valid_local.strftime("%H:%M"),
                values=values,
                mean_value=None,
                spread_override=None,
                member_count_override=len(values),
                status="OK",
                grid_lat=group[0].get("lat") if group else "",
                grid_lon=group[0].get("lon") if group else "",
            )
        )
    return stats


def render_gribstream_stats(rows: Sequence[Dict[str, Any]], stats: Sequence[Dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# GribStream AIFS ENS Stats — Istanbul LTFM",
            "",
            "- Status: `OK`." if stats else "- Status: `NO_ROWS`.",
            f"- Raw rows: `{len(rows)}`.",
            "- Request used explicit `members: 0..50`; GribStream defaults to member 0 only if this is omitted.",
            "- Response format: CSV converted into JSON artifact; temperatures converted K → °C.",
            "",
            render_stats_table(stats) if stats else "_No usable member rows parsed._",
            "",
            "**Period spread summary:**",
            "",
            render_period_spread_table(stats) if stats else "_No spread summary available._",
        ]
    )


def read_grib_nearest_temperature(payload: bytes) -> Tuple[float, float, float]:
    ensure_grib_path()
    import xarray as xr  # type: ignore

    with tempfile.NamedTemporaryFile(suffix=".grib2", delete=False) as handle:
        handle.write(payload)
        temp_path = handle.name
    try:
        ds = xr.open_dataset(temp_path, engine="cfgrib", backend_kwargs={"indexpath": ""})
        variable_name = "t2m" if "t2m" in ds else ("2t" if "2t" in ds else next(iter(ds.data_vars)))
        field = ds[variable_name]
        lon = LTFM_LON if LTFM_LON >= 0 else LTFM_LON + 360
        if "longitude" in field.coords:
            max_lon = float(field.longitude.max())
            if max_lon > 180 and lon < 0:
                lon += 360
            selected = field.sel(latitude=LTFM_LAT, longitude=lon, method="nearest")
            grid_lat = float(selected.latitude.values)
            grid_lon = float(selected.longitude.values)
        else:
            selected = field
            grid_lat = math.nan
            grid_lon = math.nan
        value = float(selected.values)
        if value > 150:
            value -= 273.15
        return value, grid_lat, grid_lon
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def grib_range_from_gefs_idx(idx_text: str, parameter: str, level: str) -> Tuple[int, int]:
    lines = [line for line in idx_text.splitlines() if line.strip()]
    for idx, line in enumerate(lines):
        parts = line.split(":")
        if len(parts) < 5:
            continue
        if parts[3] == parameter and parts[4] == level:
            start = int(parts[1])
            if idx + 1 >= len(lines):
                raise ValueError("Target GRIB message is last in .idx; cannot infer byte end.")
            end = int(lines[idx + 1].split(":")[1]) - 1
            return start, end
    raise ValueError(f"{parameter}:{level} not found in GEFS index")


def default_member_row(
    source: str,
    run_date: str,
    cycle: str,
    member: str,
    step: int,
    valid_utc: datetime,
    valid_local: datetime,
) -> Dict[str, Any]:
    return {
        "source": source,
        "run_date": run_date,
        "run_cycle": cycle,
        "member": member,
        "forecast_hour": step,
        "valid_time_utc": valid_utc.isoformat().replace("+00:00", "Z"),
        "valid_date_local": valid_local.date().isoformat(),
        "valid_hour_local": valid_local.strftime("%H:%M"),
        "temp_c": "",
        "grid_lat": "",
        "grid_lon": "",
        "status": "PENDING",
        "error": "",
    }


def stats_from_member_rows(source: str, rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in rows:
        if row.get("status") != "OK":
            continue
        key = (str(row.get("valid_date_local") or ""), str(row.get("forecast_hour") or ""))
        grouped.setdefault(key, []).append(row)
    stats = []
    for (valid_date, forecast_hour), group in sorted(grouped.items()):
        values = [value for row in group for value in [safe_float(row.get("temp_c"))] if value is not None]
        if not values:
            continue
        first = group[0]
        stats.append(
            stat_row(
                source=source,
                run_date=str(first.get("run_date") or RUN_DATE_COMPACT),
                run_cycle=str(first.get("run_cycle") or ""),
                forecast_hour=forecast_hour,
                valid_time_utc=str(first.get("valid_time_utc") or ""),
                valid_date_local=valid_date,
                valid_hour_local=str(first.get("valid_hour_local") or ""),
                values=values,
                mean_value=None,
                spread_override=None,
                member_count_override=len(values),
                status="OK",
                grid_lat=str(first.get("grid_lat") or ""),
                grid_lon=str(first.get("grid_lon") or ""),
            )
        )
    return stats


def stat_row(
    source: str,
    run_date: str,
    run_cycle: str,
    forecast_hour: Any,
    valid_time_utc: str,
    valid_date_local: str,
    valid_hour_local: str,
    values: Sequence[float],
    mean_value: Optional[float],
    spread_override: Optional[float],
    member_count_override: Any,
    status: str,
    grid_lat: Any,
    grid_lon: Any,
) -> Dict[str, Any]:
    value_mean = mean(values) if values else mean_value
    spread = spread_override if spread_override is not None else (pstdev(values) if len(values) >= 2 else 0.0 if values else None)
    p05 = percentile(values, 5) if values else None
    p95 = percentile(values, 95) if values else None
    return {
        "source": source,
        "run_date": run_date,
        "run_cycle": run_cycle,
        "forecast_hour": forecast_hour,
        "valid_time_utc": valid_time_utc,
        "valid_date_local": valid_date_local,
        "valid_hour_local": valid_hour_local,
        "member_count": member_count_override,
        "mean_c": fmt(value_mean),
        "spread_c": fmt(spread),
        "min_c": fmt(min(values) if values else None),
        "max_c": fmt(max(values) if values else None),
        "p05_c": fmt(p05),
        "p95_c": fmt(p95),
        "tail_range_c": fmt((p95 - p05) if p05 is not None and p95 is not None else None),
        "grid_lat": grid_lat,
        "grid_lon": grid_lon,
        "status": status,
    }


def render_openmeteo_stats(rows: Sequence[Dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# Open-Meteo Ensemble Mean/Raw Baseline — Istanbul LTFM",
            "",
            f"- Date: `{RUN_DATE}`.",
            f"- Coordinates: `{LTFM_LAT}, {LTFM_LON}`.",
            "- Note: `gfs_seamless_eps` from the brief is not accepted by Open-Meteo; current accepted model `gfs_seamless` was used.",
            "- Output includes JSON raw payload plus per-day 15:00 local mean/spread rows.",
            "",
            render_stats_table(rows),
            "",
            "**Baseline spread:**",
            "",
            render_period_spread_table(rows),
        ]
    )


def render_gefs_stats(run_date: str, cycle: str, rows: Sequence[Dict[str, Any]], stats: Sequence[Dict[str, Any]]) -> str:
    ok_count = sum(1 for row in rows if row.get("status") == "OK")
    return "\n".join(
        [
            "# NOAA GEFS Raw Stats — Istanbul LTFM",
            "",
            f"- Run: `{run_date} {cycle}z`.",
            f"- Parsed member-step rows: `{ok_count}/{len(rows)}`.",
            "- Scope: Tmax-hour sample at 15:00 local for up to 10 forecast days.",
            "- Method: public NOAA S3 `.idx` + HTTP byte-range for `TMP:2 m above ground`, parsed with `cfgrib/xarray`.",
            "- Caveat: this is lighter than full 0-384h extraction, but enough to test trading spread at the market-relevant hour.",
            "",
            render_stats_table(stats),
            "",
            "**Period spread summary:**",
            "",
            render_period_spread_table(stats),
        ]
    )


def render_ecmwf_stats(rows: Sequence[Dict[str, Any]], stats: Sequence[Dict[str, Any]], max_days: int) -> str:
    ok_count = sum(1 for row in rows if row.get("status") == "OK")
    status = "PARTIAL" if ok_count else "BLOCKED"
    return "\n".join(
        [
            "# ECMWF AWS Raw AIFS ENS Stats — Istanbul LTFM",
            "",
            f"- Status: `{status}`.",
            f"- Parsed member-step rows: `{ok_count}/{len(rows)}`.",
            f"- Scope: AIFS ENS PF, Tmax-hour sample for `{max_days}` forecast days.",
            "- Method: public ECMWF AWS `.index` + HTTP byte-range for `param=2t`, parsed with `cfgrib/xarray`.",
            "- Caveat: full 10-day, 51-member raw ECMWF extraction is heavier; this pass intentionally samples to assess whether AWS raw is worth deeper integration.",
            "",
            render_stats_table(stats) if stats else "_No usable ECMWF AWS temperature rows parsed._",
            "",
            "**Period spread summary:**",
            "",
            render_period_spread_table(stats) if stats else "_No spread summary available._",
        ]
    )


def render_blocked_stats(title: str, reason: str) -> str:
    return "\n".join([f"# {title}", "", f"- Status: `BLOCKED`.", f"- Reason: {reason}", "- No synthetic data created."])


def write_comparison(
    openmeteo_stats: Sequence[Dict[str, Any]],
    gefs_stats: Sequence[Dict[str, Any]],
    ecmwf_stats: Sequence[Dict[str, Any]],
    statuses: Sequence[SourceStatus],
    gribstream_stats: Sequence[Dict[str, Any]] = (),
) -> None:
    all_stats = list(openmeteo_stats) + list(gefs_stats) + list(ecmwf_stats) + list(gribstream_stats)
    sources = [
        "openmeteo_gfs_seamless",
        "openmeteo_ecmwf_ifs025_ensemble",
        "openmeteo_ecmwf_aifs025_ensemble",
        "noaa_gefs_raw",
        "gribstream_aifs_ens",
        "ecmwf_aws_aifs_ens_raw",
    ]
    lines = [
        "# Istanbul LTFM — Free Ensemble Sources Comparison",
        "",
        f"- Date: `{RUN_DATE}`.",
        f"- Coordinates: `{LTFM_LAT}, {LTFM_LON}`.",
        f"- Tmax hour: `{TMAX_HOUR_LOCAL}:00 local`.",
        "- Guardrail: analysis/report layer only; live runtime/truth untouched.",
        "",
        "| Source | Days 1-3 spread | Days 4-7 spread | Days 8-10 spread | Max spread | Tail range max | Integration complexity | Access status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for source in sources:
        source_rows = [row for row in all_stats if row.get("source") == source]
        lines.append(
            "| "
            + " | ".join(
                [
                    source,
                    fmt(period_avg_spread(source_rows, 1, 3)),
                    fmt(period_avg_spread(source_rows, 4, 7)),
                    fmt(period_avg_spread(source_rows, 8, 10)),
                    fmt(max_numeric(source_rows, "spread_c")),
                    fmt(max_numeric(source_rows, "tail_range_c")),
                    integration_complexity(source),
                    status_for_source(source, statuses),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Source Status",
            "",
            "| Source | Status | Rows | Message |",
            "| --- | --- | ---: | --- |",
        ]
    )
    for status in statuses:
        lines.append(f"| {status.source} | `{status.status}` | {status.rows} | {status.message} |")
    lines.extend(
        [
            "",
            "## Useful-Signal Checks",
            "",
            render_usefulness_checks(all_stats),
        ]
    )
    write_text(COMPARISON_PATH, "\n".join(lines))


def write_verdict(
    openmeteo_stats: Sequence[Dict[str, Any]],
    gefs_stats: Sequence[Dict[str, Any]],
    ecmwf_stats: Sequence[Dict[str, Any]],
    statuses: Sequence[SourceStatus],
    gribstream_stats: Sequence[Dict[str, Any]] = (),
) -> None:
    all_stats = list(openmeteo_stats) + list(gefs_stats) + list(ecmwf_stats) + list(gribstream_stats)
    winner_spread = winner_by_metric(all_stats, "spread_c")
    winner_tail = winner_by_metric(all_stats, "tail_range_c")
    openmeteo_access = "Open-Meteo ECMWF/AIFS ensemble JSON"
    gefs_useful = source_beats_reference(all_stats, "noaa_gefs_raw", "openmeteo_gfs_seamless", margin=0.5, min_days=3)
    gribstream_useful = source_beats_reference(all_stats, "gribstream_aifs_ens", "noaa_gefs_raw", margin=0.5, min_days=3)
    ecmwf_useful = source_beats_reference(all_stats, "ecmwf_aws_aifs_ens_raw", "noaa_gefs_raw", margin=0.5, min_days=2)
    max_spread = max_numeric(all_stats, "spread_c")
    lines = [
        "# Trading Verdict — Istanbul Free Ensemble Sources",
        "",
        f"- Date: `{RUN_DATE}`.",
        "- Scope: source exploration only; no production integration performed.",
        "",
        "## Answers",
        "",
        f"1. **Max spread:** `{winner_spread[0]}` at `{fmt(winner_spread[1])}°C`.",
        f"2. **Largest tail range:** `{winner_tail[0]}` with p05-p95 range `{fmt(winner_tail[1])}°C`.",
        f"3. **Best accessibility:** `{openmeteo_access}` because it is JSON, no token, no GRIB toolchain.",
        "4. **Best raw independent cross-check:** `NOAA GEFS raw` if parsed rows are complete enough; it is free/public but needs GRIB byte-range parsing.",
        "",
        "## Recommendation",
        "",
        "| Role | Source | Why |",
        "| --- | --- | --- |",
    ]
    if max_spread is None or max_spread <= 1.5:
        lines.append("| PRIMARY | Open-Meteo ECMWF/AIFS ensemble JSON | Free ensembles did not yet show enough spread to justify heavier production work. |")
        lines.append("| BACKUP | NOAA GEFS raw | Keep as a shadow tail-risk validator, not a live source. |")
        lines.append("| SKIP | GribStream / full ECMWF AWS raw | Token/heavy GRIB cost is not justified until spread/edge improves. |")
    else:
        primary = "Open-Meteo ECMWF/AIFS ensemble JSON"
        backup = "NOAA GEFS raw"
        later = "GribStream AIFS ENS" if gribstream_useful else ("ECMWF AWS AIFS ENS raw" if ecmwf_useful else "ECMWF AWS raw")
        lines.append(f"| PRIMARY | {primary} | Fastest useful integration path: low-complexity JSON, ensemble mean/spread and members available. |")
        lines.append(f"| BACKUP | {backup} | Independent public ensemble for tail-risk validation. Extra-spread gate vs Open-Meteo GFS: `{gefs_useful}`. |")
        lines.append(f"| LATER | {later} | Potentially valuable but high dev/runtime cost; keep shadow until raw AWS adds repeatable edge. |")
        lines.append(f"| SKIP | GribStream AIFS | Token works, but extra-spread gate vs GEFS is `{gribstream_useful}` in this run. |")
    lines.extend(
        [
            "",
            "## Integration Priority",
            "",
            "1. Add Open-Meteo ECMWF/AIFS ensemble fields as a shadow consensus input for Istanbul Tmax.",
            "2. Keep NOAA GEFS raw as nightly/diagnostic tail-risk evidence only; do not put it in live truth.",
            "3. Revisit ECMWF AWS raw after proving it adds >0.5°C spread over GEFS in at least 3 of 10 days.",
            "4. Keep GribStream AIFS as shadow-only until it beats GEFS/Open-Meteo spread by >0.5°C in at least 3/10 days.",
            "",
            "## Source Gate Status",
            "",
            "| Source | Status | Rows |",
            "| --- | --- | ---: |",
        ]
    )
    for status in statuses:
        lines.append(f"| {status.source} | `{status.status}` | {status.rows} |")
    write_text(VERDICT_PATH, "\n".join(lines))


def render_usefulness_checks(rows: Sequence[Dict[str, Any]]) -> str:
    checks = [
        (
            "NOAA GEFS spread > Open-Meteo GFS spread + 0.5°C in >=3/10 days",
            source_beats_reference(rows, "noaa_gefs_raw", "openmeteo_gfs_seamless", 0.5, 3),
        ),
        (
            "ECMWF AWS AIFS spread > NOAA GEFS spread + 0.5°C in >=2 sampled days",
            source_beats_reference(rows, "ecmwf_aws_aifs_ens_raw", "noaa_gefs_raw", 0.5, 2),
        ),
        (
            "GribStream AIFS spread > NOAA GEFS spread + 0.5°C in >=3/10 days",
            source_beats_reference(rows, "gribstream_aifs_ens", "noaa_gefs_raw", 0.5, 3),
        ),
        (
            "Any source spread > 1.5°C",
            any((safe_float(row.get("spread_c")) or 0.0) > 1.5 for row in rows),
        ),
    ]
    return "\n".join(f"- {label}: `{'PASS' if passed else 'FAIL'}`." for label, passed in checks)


def source_beats_reference(rows: Sequence[Dict[str, Any]], source: str, reference: str, margin: float, min_days: int) -> bool:
    by_key = {(row.get("source"), row.get("valid_date_local")): safe_float(row.get("spread_c")) for row in rows}
    wins = 0
    dates = sorted({str(row.get("valid_date_local")) for row in rows if row.get("source") == source})
    for day in dates:
        source_spread = by_key.get((source, day))
        reference_spread = by_key.get((reference, day))
        if source_spread is None or reference_spread is None:
            continue
        if source_spread > reference_spread + margin:
            wins += 1
    return wins >= min_days


def winner_by_metric(rows: Sequence[Dict[str, Any]], field: str) -> Tuple[str, Optional[float]]:
    best_source = "n/a"
    best_value: Optional[float] = None
    for row in rows:
        value = safe_float(row.get(field))
        if value is None:
            continue
        if best_value is None or value > best_value:
            best_source = str(row.get("source") or "n/a")
            best_value = value
    return best_source, best_value


def render_stats_table(rows: Sequence[Dict[str, Any]]) -> str:
    if not rows:
        return "_No rows._"
    lines = [
        "| Source | Date | Hour | Members | Mean °C | Spread °C | Min | Max | p05 | p95 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row.get("source") or ""),
                    str(row.get("valid_date_local") or ""),
                    str(row.get("valid_hour_local") or ""),
                    str(row.get("member_count") or ""),
                    str(row.get("mean_c") or ""),
                    str(row.get("spread_c") or ""),
                    str(row.get("min_c") or ""),
                    str(row.get("max_c") or ""),
                    str(row.get("p05_c") or ""),
                    str(row.get("p95_c") or ""),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def render_period_spread_table(rows: Sequence[Dict[str, Any]]) -> str:
    if not rows:
        return "_No rows._"
    sources = sorted({str(row.get("source") or "") for row in rows if row.get("source")})
    lines = [
        "| Source | Days 1-3 | Days 4-7 | Days 8-10 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for source in sources:
        source_rows = [row for row in rows if row.get("source") == source]
        lines.append(
            f"| {source} | {fmt(period_avg_spread(source_rows, 1, 3))} | {fmt(period_avg_spread(source_rows, 4, 7))} | {fmt(period_avg_spread(source_rows, 8, 10))} |"
        )
    return "\n".join(lines)


def period_avg_spread(rows: Sequence[Dict[str, Any]], start_day: int, end_day: int) -> Optional[float]:
    values = []
    base = date.fromisoformat(RUN_DATE)
    for row in rows:
        day_text = str(row.get("valid_date_local") or "")
        try:
            day_index = (date.fromisoformat(day_text) - base).days + 1
        except ValueError:
            continue
        if start_day <= day_index <= end_day:
            value = safe_float(row.get("spread_c"))
            if value is not None:
                values.append(value)
    return mean(values) if values else None


def integration_complexity(source: str) -> str:
    if source.startswith("openmeteo"):
        return "low / JSON"
    if source == "noaa_gefs_raw":
        return "medium / GRIB2 byte-range"
    if source == "ecmwf_aws_aifs_ens_raw":
        return "high / huge GRIB2 index"
    if source == "gribstream_aifs_ens":
        return "low / token JSON-or-CSV"
    return "unknown"


def status_for_source(source: str, statuses: Sequence[SourceStatus]) -> str:
    lookup = {
        "openmeteo_gfs_seamless": "Open-Meteo ensemble",
        "openmeteo_ecmwf_ifs025_ensemble": "Open-Meteo ensemble",
        "openmeteo_ecmwf_aifs025_ensemble": "Open-Meteo ensemble",
        "noaa_gefs_raw": "NOAA GEFS raw",
        "gribstream_aifs_ens": "GribStream AIFS ENS",
        "ecmwf_aws_aifs_ens_raw": "ECMWF AWS raw AIFS ENS",
    }
    name = lookup.get(source, source)
    for status in statuses:
        if status.source == name:
            return status.status
    return "n/a"


def max_numeric(rows: Sequence[Dict[str, Any]], field: str) -> Optional[float]:
    values = [value for row in rows for value in [safe_float(row.get(field))] if value is not None]
    return max(values) if values else None


def s3_key_exists(base_url: str, key: str) -> bool:
    prefix = urllib.parse.quote(key, safe="/.")
    url = f"{base_url}/?list-type=2&prefix={prefix}&max-keys=1"
    try:
        text = read_text_url(url)
    except Exception:
        return False
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return False
    for element in root.iter():
        if element.tag.endswith("Key") and element.text == key:
            return True
    return False


def read_json_url(url: str) -> Dict[str, Any]:
    text = read_text_url(url)
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("JSON response is not an object")
    return payload


def read_text_url(url: str, timeout: int = 45, retries: int = 2) -> str:
    last_error: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": HTTP_USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(0.8)
    raise RuntimeError(f"GET failed for {url}: {last_error}")


def read_binary_range(url: str, start: int, end: int, timeout: int = 60, retries: int = 2) -> bytes:
    last_error: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": HTTP_USER_AGENT,
                    "Range": f"bytes={start}-{end}",
                },
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(0.8)
    raise RuntimeError(f"Range GET failed for {url} bytes={start}-{end}: {last_error}")


def ensure_grib_path() -> None:
    import sys

    if GRIB_DEP_DIR.exists() and str(GRIB_DEP_DIR) not in sys.path:
        sys.path.insert(0, str(GRIB_DEP_DIR))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})


def stats_fieldnames() -> List[str]:
    return [
        "source",
        "run_date",
        "run_cycle",
        "forecast_hour",
        "valid_time_utc",
        "valid_date_local",
        "valid_hour_local",
        "member_count",
        "mean_c",
        "spread_c",
        "min_c",
        "max_c",
        "p05_c",
        "p95_c",
        "tail_range_c",
        "grid_lat",
        "grid_lon",
        "status",
    ]


def gefs_fieldnames() -> List[str]:
    return [
        "source",
        "run_date",
        "run_cycle",
        "member",
        "forecast_hour",
        "valid_time_utc",
        "valid_date_local",
        "valid_hour_local",
        "temp_c",
        "grid_lat",
        "grid_lon",
        "status",
        "error",
    ]


def ecmwf_fieldnames() -> List[str]:
    return gefs_fieldnames()


def parse_openmeteo_local_time(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def percentile(values: Sequence[float], percent: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * (percent / 100.0)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[int(position)]
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "n/a"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return None
    return number


def safe_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


if __name__ == "__main__":
    main()
