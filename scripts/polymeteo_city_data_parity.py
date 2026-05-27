#!/usr/bin/env python3
"""Normalize active-city data artifacts without duplicating large archives.

The live bot can support more cities than the older archive builders knew
about.  This utility creates canonical per-ICAO artifact names for every active
city while preserving the older source files as the real storage location.

It intentionally uses symlinks for large historical archives to avoid doubling
local/iCloud disk usage.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"

ACTIVE_ICAOS = (
    "UUWW",
    "LLBG",
    "LTFM",
    "EGLC",
    "ZSPD",
    "RJTT",
    "RKSI",
    "RKPK",
    "EDDM",
    "LFPB",
    "EPWA",
    "EHAM",
    "LEMD",
    "LTAC",
    "EFHK",
    "HKO",
    "KLGA",
    "KLAX",
    "KSEA",
    "KAUS",
    "KDAL",
    "KATL",
    "KHOU",
    "KORD",
    "KMIA",
    "LIMC",
    "RCSS",
    "ZUUU",
    "NZWN",
)

CANONICAL_ARCHIVE_ALIASES = {
    "UUWW_hourly_archive.csv": "moscow_hourly_archive.csv",
    "UUWW_daily_max_series.csv": "moscow_daily_max_series.csv",
    "LTFM_hourly_archive.csv": "istanbul_hourly_archive.csv",
    "LTFM_daily_max_series.csv": "istanbul_daily_max_series.csv",
    "EGLC_hourly_archive.csv": "london_hourly_archive.csv",
    "EGLC_daily_max_series.csv": "london_daily_max_series.csv",
    "LFPB_hourly_archive.csv": "paris_lfpb_hourly_archive_full.csv",
    "LFPG_hourly_archive.csv": "paris_lfpg_hourly_archive.csv",
    "HKO_hourly_archive.csv": "VHHH_hourly_archive.csv",
}

PARIS_DAILY_SOURCE = ANALYSIS_DIR / "paris_tmax_daily_series.csv"
PARIS_DAILY_TARGET = ANALYSIS_DIR / "LFPB_daily_max_series.csv"
PARIS_ERROR_TARGET = ANALYSIS_DIR / "LFPB_forecast_error_memory.csv"


def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_rows(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    tmp.replace(path)


def _safe_float(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _fmt(value: Any, digits: int = 1) -> str:
    number = _safe_float(value)
    return "" if number is None else f"{number:.{digits}f}"


def ensure_symlink(target_name: str, source_name: str, *, fix: bool) -> str:
    target = ANALYSIS_DIR / target_name
    source = ANALYSIS_DIR / source_name
    if target.exists() or target.is_symlink():
        return "exists"
    if not source.exists():
        return "source_missing"
    if fix:
        target.symlink_to(source.name)
        return "created"
    return "would_create"


def build_paris_lfpb_daily_and_error(*, fix: bool) -> dict[str, Any]:
    rows = _read_rows(PARIS_DAILY_SOURCE)
    daily_rows: list[dict[str, Any]] = []
    error_rows: list[dict[str, Any]] = []

    for row in rows:
        local_date = str(row.get("date") or row.get("local_date") or "").strip()
        tmax = _safe_float(row.get("tmax_lfpb"))
        if not local_date or tmax is None:
            continue
        daily_rows.append(
            {
                "icao": "LFPB",
                "city": "Paris Le Bourget",
                "local_date": local_date,
                "daily_max_c": _fmt(tmax),
                "daily_max_time_local": row.get("hour_of_max_local") or "",
                "observation_count": row.get("n_obs_in_window") or "",
                "source": "paris_tmax_daily_series:tmax_lfpb",
                "anchor_tmax_c": _fmt(row.get("anchor_tmax_c")),
                "forecast_error_c": _fmt(
                    None
                    if _safe_float(row.get("anchor_tmax_c")) is None
                    else tmax - float(_safe_float(row.get("anchor_tmax_c")) or 0.0)
                ),
                "anchor_source": row.get("anchor_source") or "",
                "anchor_model": row.get("anchor_model") or "",
                "anchor_run": row.get("anchor_run") or "",
                "anchor_peak_hour_local": row.get("anchor_peak_hour_local") or "",
                "avg_cloud_cover_pct": _fmt(row.get("avg_cloud_cover_pct")),
                "avg_wind_speed_kmh": _fmt(row.get("avg_wind_speed_kmh")),
            }
        )

        anchor = _safe_float(row.get("anchor_tmax_c"))
        if anchor is not None:
            error_rows.append(
                {
                    "icao": "LFPB",
                    "local_date": local_date,
                    "anchor_tmax_c": _fmt(anchor),
                    "actual_wu_tmax_c": _fmt(tmax),
                    "forecast_error_c": _fmt(tmax - anchor),
                    "anchor_source": row.get("anchor_source") or "paris_tmax_daily_series_proxy",
                    "anchor_model": row.get("anchor_model") or "",
                    "anchor_run": row.get("anchor_run") or "",
                    "anchor_peak_hour_local": row.get("anchor_peak_hour_local") or "",
                    "avg_cloud_cover_pct": _fmt(row.get("avg_cloud_cover_pct")),
                    "avg_wind_speed_kmh": _fmt(row.get("avg_wind_speed_kmh")),
                }
            )

    if fix:
        _write_rows(
            PARIS_DAILY_TARGET,
            daily_rows,
            [
                "icao",
                "city",
                "local_date",
                "daily_max_c",
                "daily_max_time_local",
                "observation_count",
                "source",
                "anchor_tmax_c",
                "forecast_error_c",
                "anchor_source",
                "anchor_model",
                "anchor_run",
                "anchor_peak_hour_local",
                "avg_cloud_cover_pct",
                "avg_wind_speed_kmh",
            ],
        )
        _write_rows(
            PARIS_ERROR_TARGET,
            error_rows,
            [
                "icao",
                "local_date",
                "anchor_tmax_c",
                "actual_wu_tmax_c",
                "forecast_error_c",
                "anchor_source",
                "anchor_model",
                "anchor_run",
                "anchor_peak_hour_local",
                "avg_cloud_cover_pct",
                "avg_wind_speed_kmh",
            ],
        )

    return {"daily_rows": len(daily_rows), "error_rows": len(error_rows)}


def count_csv_rows(path: Path) -> int | None:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return max(0, sum(1 for _ in handle) - 1)
    except OSError:
        return None


def build_matrix() -> list[dict[str, Any]]:
    matrix = []
    for icao in ACTIVE_ICAOS:
        hourly = count_csv_rows(ANALYSIS_DIR / f"{icao}_hourly_archive.csv")
        daily = count_csv_rows(ANALYSIS_DIR / f"{icao}_daily_max_series.csv")
        error = count_csv_rows(ANALYSIS_DIR / f"{icao}_forecast_error_memory.csv")
        gaps = []
        if hourly is None:
            gaps.append("hourly_archive")
        if daily is None:
            gaps.append("daily_max_series")
        if error is None:
            gaps.append("forecast_error_memory")
        if error is not None and error < 30:
            gaps.append("thin_forecast_error_memory")
        matrix.append(
            {
                "icao": icao,
                "hourly_rows": hourly,
                "daily_rows": daily,
                "forecast_error_rows": error,
                "status": "ok" if not gaps else "needs_attention",
                "gaps": "|".join(gaps),
            }
        )
    return matrix


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize active-city data artifact names and report parity.")
    parser.add_argument("--fix", action="store_true", help="Create canonical symlinks and Paris/LFPB derived files.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    actions = []
    for target_name, source_name in CANONICAL_ARCHIVE_ALIASES.items():
        actions.append(
            {
                "target": target_name,
                "source": source_name,
                "status": ensure_symlink(target_name, source_name, fix=args.fix),
            }
        )
    paris_lfpb = build_paris_lfpb_daily_and_error(fix=args.fix)
    matrix = build_matrix()

    payload = {"fix": args.fix, "actions": actions, "paris_lfpb": paris_lfpb, "matrix": matrix}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("actions")
        for action in actions:
            print(f"- {action['target']} <- {action['source']}: {action['status']}")
        print(f"LFPB daily rows={paris_lfpb['daily_rows']} error rows={paris_lfpb['error_rows']}")
        print("matrix")
        for row in matrix:
            print(
                f"{row['icao']}: hourly={row['hourly_rows']} daily={row['daily_rows']} "
                f"error={row['forecast_error_rows']} status={row['status']} gaps={row['gaps']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
