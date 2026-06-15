#!/usr/bin/env python3
from __future__ import annotations

"""Build a tiny Herbie/xarray Tmax shadow run for pilot cities.

This expands the first successful Herbie probe from a single valid time into a
small lead-time sweep. It remains report-only and does not affect live trading
or card decisions.
"""

import argparse
import csv
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_herbie_probe import (  # noqa: E402
    DEFAULT_CITY_CODES,
    DEFAULT_CACHE_DIR,
    MODEL_SPECS,
    PILOT_CITIES,
    TMP_2M_SEARCH,
    candidate_cycles,
    extract_city_temperature_c,
    parse_csv_ints,
    parse_csv_strings,
    probe_metadata,
)


DEFAULT_JSONL_PATH = BASE_DIR / "data" / "polymeteo2_herbie_tmax_shadow.jsonl"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_tmax_shadow_latest.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_tmax_shadow_latest.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_tmax_shadow_latest.md"
DEFAULT_FXX = "0,3,6,9,12,15,18,21,24,27,30,33,36"
DEFAULT_MODEL_IDS = "gefs_c00_atmos25,gefs_p01_atmos25,gefs_p02_atmos25,gefs_p03_atmos25,gefs_p04_atmos25,gefs_p05_atmos25"


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def safe_error(exc: BaseException) -> str:
    message = str(exc).splitlines()[0] if str(exc) else repr(exc)
    return f"{type(exc).__name__}: {message}"


def local_valid_fields(valid_utc: str, tz_name: str) -> Dict[str, str]:
    try:
        valid_dt = datetime.fromisoformat(str(valid_utc).replace("Z", "+00:00"))
        if valid_dt.tzinfo is None:
            valid_dt = valid_dt.replace(tzinfo=timezone.utc)
        local_dt = valid_dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return {"valid_local_date": "", "valid_local_time": "", "valid_local_tz": tz_name}
    return {
        "valid_local_date": local_dt.date().isoformat(),
        "valid_local_time": local_dt.strftime("%H:%M"),
        "valid_local_tz": tz_name,
    }


def get_model_spec(model_id: str):
    for spec in MODEL_SPECS:
        if spec.model_id == model_id:
            return spec
    known = ", ".join(spec.model_id for spec in MODEL_SPECS)
    raise SystemExit(f"Unknown model_id {model_id!r}. Known: {known}")


def parse_model_ids(raw: str) -> List[str]:
    values = [chunk.strip() for chunk in str(raw or "").split(",") if chunk.strip()]
    return values or [chunk.strip() for chunk in DEFAULT_MODEL_IDS.split(",")]


def choose_cycle(now_utc: datetime, *, lookback: int, delay_hours: int) -> datetime:
    return candidate_cycles(now_utc, lookback=lookback, delay_hours=delay_hours)[0]


def extract_lead_rows(
    *,
    generated_at: str,
    city_codes: Sequence[str],
    metadata: Mapping[str, Any],
    herbie_file: Any,
    cache_dir: Path,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    local_grib = ""
    local_size_bytes: Optional[int] = None
    try:
        ds = herbie_file.xarray(TMP_2M_SEARCH, save_dir=cache_dir, remove_grib=False, overwrite=False)
        if isinstance(ds, list):
            ds = ds[0]
        local_grib = str(getattr(ds, "attrs", {}).get("local_grib") or "")
        if local_grib and Path(local_grib).exists():
            local_size_bytes = Path(local_grib).stat().st_size
        for icao in city_codes:
            profile = PILOT_CITIES[icao]
            extracted = extract_city_temperature_c(ds, lat=float(profile["lat"]), lon=float(profile["lon"]))
            status = extracted.pop("status", "unknown")
            error = extracted.pop("error", "")
            local_fields = local_valid_fields(str(metadata.get("valid_utc") or ""), str(profile.get("tz") or "UTC"))
            rows.append(
                {
                    "schema_version": 1,
                    "generated_at_utc": generated_at,
                    "mode": "shadow_only",
                    "phase": "lead_sweep",
                    "icao": icao,
                    "city": profile["city"],
                    "lat": profile["lat"],
                    "lon": profile["lon"],
                    "tz": profile.get("tz"),
                    **metadata,
                    **local_fields,
                    "download_status": status,
                    "download_error": error,
                    "local_grib": local_grib,
                    "local_grib_size_bytes": local_size_bytes,
                    **extracted,
                }
            )
        close = getattr(ds, "close", None)
        if callable(close):
            close()
    except Exception as exc:
        error = safe_error(exc)
        for icao in city_codes:
            profile = PILOT_CITIES[icao]
            local_fields = local_valid_fields(str(metadata.get("valid_utc") or ""), str(profile.get("tz") or "UTC"))
            rows.append(
                {
                    "schema_version": 1,
                    "generated_at_utc": generated_at,
                    "mode": "shadow_only",
                    "phase": "lead_sweep",
                    "icao": icao,
                    "city": profile["city"],
                    "lat": profile["lat"],
                    "lon": profile["lon"],
                    "tz": profile.get("tz"),
                    **metadata,
                    **local_fields,
                    "download_status": "error",
                    "download_error": error,
                    "local_grib": local_grib,
                    "local_grib_size_bytes": local_size_bytes,
                }
            )
    return rows


def probe_metadata_with_retries(
    spec: Any,
    *,
    cycle: datetime,
    fxx: int,
    cache_dir: Path,
    retries: int,
) -> tuple[Dict[str, Any], Optional[Any], List[Dict[str, Any]]]:
    attempts: List[Dict[str, Any]] = []
    selected_metadata: Dict[str, Any] = {}
    selected_herbie: Optional[Any] = None
    for retry_idx in range(max(0, retries) + 1):
        metadata, herbie_file = probe_metadata(spec, cycle=cycle, fxx=int(fxx), cache_dir=cache_dir)
        metadata = dict(metadata)
        metadata["metadata_try"] = retry_idx + 1
        attempts.append(metadata)
        selected_metadata = metadata
        selected_herbie = herbie_file
        if herbie_file is not None or metadata.get("status") != "metadata_error":
            break
        if retry_idx < retries:
            time.sleep(min(2.0, 0.5 * (retry_idx + 1)))
    return selected_metadata, selected_herbie, attempts


def summarize_tmax_by_city(rows: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[tuple[str, str, str, str], List[Mapping[str, Any]]] = {}
    for row in rows:
        if row.get("download_status") != "ok":
            continue
        try:
            temp_c = float(row["temperature_c"])
        except (KeyError, TypeError, ValueError):
            continue
        if temp_c != temp_c:
            continue
        local_date = str(row.get("valid_local_date") or "")
        if not local_date:
            continue
        model_id = str(row.get("model_id") or "")
        member = str(row.get("member") or "")
        grouped.setdefault((str(row.get("icao")), local_date, model_id, member), []).append(row)

    summaries: List[Dict[str, Any]] = []
    for (icao, local_date, _model_id, _member), city_rows in sorted(grouped.items()):
        best = max(city_rows, key=lambda row: (float(row["temperature_c"]), str(row.get("valid_utc") or "")))
        temps = [float(row["temperature_c"]) for row in city_rows]
        summaries.append(
            {
                "schema_version": 1,
                "generated_at_utc": best.get("generated_at_utc"),
                "mode": "shadow_only",
                "phase": "tmax_summary",
                "icao": icao,
                "city": best.get("city"),
                "tz": best.get("tz"),
                "local_date": local_date,
                "model_id": best.get("model_id"),
                "model": best.get("model"),
                "product": best.get("product"),
                "member": best.get("member"),
                "cycle_utc": best.get("cycle_utc"),
                "tmax_c": round(float(best["temperature_c"]), 2),
                "tmax_valid_utc": best.get("valid_utc"),
                "tmax_local_time": best.get("valid_local_time"),
                "tmax_fxx": best.get("fxx"),
                "lead_count": len(city_rows),
                "min_temp_c": round(min(temps), 2),
                "max_temp_c": round(max(temps), 2),
            }
        )
    return summaries


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        raise ValueError("percentile requires at least one value")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[int(position)]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def nearest_whole_bucket(temp_c: float) -> Optional[int]:
    lower = math.floor(temp_c)
    fraction = temp_c - lower
    if math.isclose(fraction, 0.5, abs_tol=1e-9):
        return None
    return int(lower if fraction < 0.5 else lower + 1)


def summarize_ensemble_tmax(member_summaries: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[tuple[str, str], List[Mapping[str, Any]]] = {}
    for row in member_summaries:
        try:
            tmax_c = float(row["tmax_c"])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(tmax_c):
            continue
        local_date = str(row.get("local_date") or "")
        if not local_date:
            continue
        grouped.setdefault((str(row.get("icao")), local_date), []).append(row)

    summaries: List[Dict[str, Any]] = []
    for (icao, local_date), rows in sorted(grouped.items()):
        temps = [float(row["tmax_c"]) for row in rows]
        bucket_counts: Dict[str, int] = {}
        boundary_half_count = 0
        for temp in temps:
            bucket = nearest_whole_bucket(temp)
            if bucket is None:
                boundary_half_count += 1
                continue
            bucket_counts[str(bucket)] = bucket_counts.get(str(bucket), 0) + 1

        member_count = len(temps)
        bucket_probabilities = {
            bucket: round(count / member_count, 3)
            for bucket, count in sorted(bucket_counts.items(), key=lambda item: int(item[0]))
        }
        top_bucket = ""
        top_bucket_probability = 0.0
        if bucket_probabilities:
            top_bucket, top_bucket_probability = max(
                bucket_probabilities.items(),
                key=lambda item: (float(item[1]), -abs(int(item[0]) - round(statistics.median(temps)))),
            )

        first = rows[0]
        model_ids = sorted({str(row.get("model_id") or "") for row in rows if row.get("model_id")})
        models = sorted({str(row.get("model") or "") for row in rows if row.get("model")})
        products = sorted({str(row.get("product") or "") for row in rows if row.get("product")})
        if len(model_ids) == 1:
            summary_model_id = model_ids[0]
        elif model_ids:
            summary_model_id = "ensemble:" + ",".join(model_ids)
        else:
            summary_model_id = "ensemble"
        summaries.append(
            {
                "schema_version": 1,
                "generated_at_utc": first.get("generated_at_utc"),
                "mode": "shadow_only",
                "phase": "ensemble_tmax_summary",
                "icao": icao,
                "city": first.get("city"),
                "tz": first.get("tz"),
                "local_date": local_date,
                "model_id": summary_model_id,
                "model": models[0] if len(models) == 1 else ",".join(models),
                "product": products[0] if len(products) == 1 else ",".join(products),
                "cycle_utc": first.get("cycle_utc"),
                "member_count": member_count,
                "members": ",".join(str(row.get("member") or "") for row in rows),
                "tmax_mean_c": round(statistics.fmean(temps), 2),
                "tmax_p10_c": round(percentile(temps, 0.10), 2),
                "tmax_p50_c": round(percentile(temps, 0.50), 2),
                "tmax_p90_c": round(percentile(temps, 0.90), 2),
                "tmax_min_c": round(min(temps), 2),
                "tmax_max_c": round(max(temps), 2),
                "tmax_spread_c": round(max(temps) - min(temps), 2),
                "bucket_probabilities": bucket_probabilities,
                "top_bucket": top_bucket,
                "top_bucket_probability": top_bucket_probability,
                "boundary_half_count": boundary_half_count,
            }
        )
    return summaries


def run_tmax_shadow(
    *,
    city_codes: Sequence[str],
    fxx_values: Sequence[int],
    model_ids: Sequence[str],
    cycle_lookback: int,
    cycle_delay_hours: int,
    cache_dir: Path,
    metadata_retries: int = 3,
    now_utc: Optional[datetime] = None,
    cycle_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    generated_at = iso_utc(datetime.now(timezone.utc))
    now = now_utc or datetime.now(timezone.utc)
    cycle = cycle_utc or choose_cycle(now, lookback=cycle_lookback, delay_hours=cycle_delay_hours)

    attempts: List[Dict[str, Any]] = []
    lead_rows: List[Dict[str, Any]] = []
    for model_id in model_ids:
        spec = get_model_spec(model_id)
        for fxx in fxx_values:
            metadata, herbie_file, metadata_attempts = probe_metadata_with_retries(
                spec,
                cycle=cycle,
                fxx=int(fxx),
                cache_dir=cache_dir,
                retries=metadata_retries,
            )
            attempts.extend(metadata_attempts)
            if herbie_file is None:
                continue
            lead_rows.extend(
                extract_lead_rows(
                    generated_at=generated_at,
                    city_codes=city_codes,
                    metadata=metadata,
                    herbie_file=herbie_file,
                    cache_dir=cache_dir,
                )
            )

    summaries = summarize_tmax_by_city(lead_rows)
    ensemble_summaries = summarize_ensemble_tmax(summaries)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "shadow_only",
        "search": TMP_2M_SEARCH,
        "cache_dir": str(cache_dir),
        "model_ids": list(model_ids),
        "metadata_retries": metadata_retries,
        "cycle_utc": iso_utc(cycle),
        "cities": list(city_codes),
        "fxx_values": list(fxx_values),
        "attempts": attempts,
        "lead_rows": lead_rows,
        "tmax_summary": summaries,
        "ensemble_tmax_summary": ensemble_summaries,
    }


def write_json(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(rows: Iterable[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def output_rows(payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    return (
        list(payload.get("lead_rows") or [])
        + list(payload.get("tmax_summary") or [])
        + list(payload.get("ensemble_tmax_summary") or [])
    )


def missing_herbie_runtime(payload: Mapping[str, Any]) -> bool:
    attempts = list(payload.get("attempts") or [])
    if not attempts:
        return False
    failed = [
        row
        for row in attempts
        if row.get("status") == "metadata_error"
        and "ModuleNotFoundError: No module named 'herbie'" in str(row.get("error") or "")
    ]
    return len(failed) == len(attempts)


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "generated_at_utc",
        "phase",
        "icao",
        "city",
        "model_id",
        "member",
        "cycle_utc",
        "fxx",
        "valid_utc",
        "valid_local_date",
        "valid_local_time",
        "download_status",
        "temperature_c",
        "tmax_c",
        "tmax_valid_utc",
        "local_date",
        "tmax_local_time",
        "tmax_fxx",
        "lead_count",
        "member_count",
        "tmax_mean_c",
        "tmax_p10_c",
        "tmax_p50_c",
        "tmax_p90_c",
        "tmax_min_c",
        "tmax_max_c",
        "tmax_spread_c",
        "top_bucket",
        "top_bucket_probability",
        "bucket_probabilities",
        "boundary_half_count",
        "nearest_lat",
        "nearest_lon",
        "local_grib_size_bytes",
        "download_error",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_markdown(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lead_rows = list(payload.get("lead_rows") or [])
    member_summaries = list(payload.get("tmax_summary") or [])
    ensemble_summaries = list(payload.get("ensemble_tmax_summary") or [])
    ok_rows = [row for row in lead_rows if row.get("download_status") == "ok"]
    attempts = list(payload.get("attempts") or [])
    lines = [
        "# Polymeteo 2.0 Herbie Tmax Shadow",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Models: `{', '.join(str(value) for value in payload.get('model_ids') or [])}`",
        f"Cycle: `{payload.get('cycle_utc')}`",
        f"Search: `{payload.get('search')}`",
        f"FXX: `{', '.join(str(v) for v in payload.get('fxx_values') or [])}`",
        f"Metadata retries: `{payload.get('metadata_retries')}`",
        "",
        "## Bottom Line",
        "",
    ]
    if member_summaries:
        lines.append(f"- Lead sweep extracted **{len(ok_rows)}** city/lead temperature rows.")
        lines.append(f"- Member Tmax summaries: **{len(member_summaries)}**.")
        lines.append(f"- Ensemble Tmax summaries: **{len(ensemble_summaries)}**.")
    else:
        lines.append("- Lead sweep did not produce usable Tmax candidates.")

    lines.extend(
        [
            "",
            "## Ensemble Tmax Candidates",
            "",
            "| City | Local date | Members | P50 | Mean | P10-P90 | Range | Top rounded bucket |",
            "|---|---|---:|---:|---:|---|---|---|",
        ]
    )
    for row in ensemble_summaries:
        top_bucket = row.get("top_bucket") or "—"
        top_probability = row.get("top_bucket_probability")
        if top_bucket != "—" and top_probability != "":
            top_bucket = f"{top_bucket}C ({round(float(top_probability) * 100)}%)"
        lines.append(
            "| {city} | {date} | {members} | {p50}C | {mean}C | {p10}C to {p90}C | {lo}C to {hi}C | {top} |".format(
                city=row.get("city"),
                date=row.get("local_date"),
                members=row.get("member_count"),
                p50=row.get("tmax_p50_c"),
                mean=row.get("tmax_mean_c"),
                p10=row.get("tmax_p10_c"),
                p90=row.get("tmax_p90_c"),
                lo=row.get("tmax_min_c"),
                hi=row.get("tmax_max_c"),
                top=top_bucket,
            )
        )

    lines.extend(
        [
            "",
            "## Member Tmax Candidates",
            "",
            "| City | Local date | Model | Member | Tmax | Local time | Valid UTC | FXX | Leads | Range |",
            "|---|---|---|---|---:|---|---|---:|---:|---|",
        ]
    )
    for row in member_summaries:
        lines.append(
            "| {city} | {date} | {model} | {member} | {tmax}C | {local_time} | `{valid}` | {fxx} | {count} | {lo}C to {hi}C |".format(
                city=row.get("city"),
                date=row.get("local_date"),
                model=row.get("model_id"),
                member=row.get("member") or "—",
                tmax=row.get("tmax_c"),
                local_time=row.get("tmax_local_time"),
                valid=row.get("tmax_valid_utc"),
                fxx=row.get("tmax_fxx"),
                count=row.get("lead_count"),
                lo=row.get("min_temp_c"),
                hi=row.get("max_temp_c"),
            )
        )

    lines.extend(
        [
            "",
            "## Lead Rows",
            "",
            "| City | Local date | Local time | FXX | Valid UTC | T2M | Grid point |",
            "|---|---|---|---:|---|---:|---|",
        ]
    )
    for row in ok_rows:
        grid = "—"
        if row.get("nearest_lat") is not None and row.get("nearest_lon") is not None:
            grid = f"{row.get('nearest_lat')}, {row.get('nearest_lon')}"
        lines.append(
            "| {city} | {date} | {local_time} | {fxx} | `{valid}` | {temp}C | {grid} |".format(
                city=row.get("city"),
                date=row.get("valid_local_date"),
                local_time=row.get("valid_local_time"),
                fxx=row.get("fxx"),
                valid=row.get("valid_utc"),
                temp=row.get("temperature_c"),
                grid=grid,
            )
        )

    failed = [row for row in attempts if row.get("status") != "metadata_ok"]
    lines.extend(["", "## Metadata Failures", ""])
    if not failed:
        lines.append("- None.")
    else:
        for row in failed[:20]:
            lines.append(
                "- `{model}` F{fxx}: {status} `{error}`".format(
                    model=row.get("model_id"),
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
            "1. Expand member count after this first ensemble slice stays clean.",
            "2. Calibrate rounded bucket probabilities against WU/METAR closeout.",
            "3. Score against WU/METAR closeout before any live influence.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", default=DEFAULT_CITY_CODES)
    parser.add_argument("--fxx", default=DEFAULT_FXX)
    parser.add_argument("--model-ids", default=DEFAULT_MODEL_IDS)
    parser.add_argument("--cycle-lookback", type=int, default=6)
    parser.add_argument("--cycle-delay-hours", type=int, default=6)
    parser.add_argument("--cycle-utc", default=None, help="Explicit historical cycle, e.g. 2026-05-08T00:00:00+00:00")
    parser.add_argument("--metadata-retries", type=int, default=3)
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

    payload = run_tmax_shadow(
        city_codes=city_codes,
        fxx_values=parse_csv_ints(args.fxx),
        model_ids=parse_model_ids(args.model_ids),
        cycle_lookback=args.cycle_lookback,
        cycle_delay_hours=args.cycle_delay_hours,
        cache_dir=args.cache_dir,
        metadata_retries=args.metadata_retries,
        cycle_utc=datetime.fromisoformat(args.cycle_utc.replace("Z", "+00:00")) if args.cycle_utc else None,
    )
    rows = output_rows(payload)
    if not rows and missing_herbie_runtime(payload):
        print(
            "polymeteo_2_0_herbie_tmax_shadow: Herbie runtime is unavailable; "
            "run through scripts/run_polymeteo2_conda_herbie.sh",
            file=sys.stderr,
        )
        return 127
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
