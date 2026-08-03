#!/usr/bin/env python3
from __future__ import annotations

"""Build shadow Polymeteo 2.0 exact-bucket probability surfaces.

This is a bridge step toward KDE. It uses the current active ensemble plus
historical forecast-error calibration. It is report-only and must not be used
for execution.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.bucket_probability_surface import (  # noqa: E402
    build_normal_ensemble_surface,
    compact_probability_string,
    surface_to_rows,
)
from forecast.normal_bucket_probabilities import load_normal_error_calibration  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bucket_probabilities_shadow.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bucket_probabilities_shadow.json"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bucket_probabilities_shadow.md"


def _safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _latest_snapshot_path(snapshot_dir: Path) -> Optional[Path]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    return paths[-1] if paths else None


def _load_snapshots(path: Path) -> Iterable[Mapping[str, Any]]:
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload


def _latest_by_station(snapshots: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    latest: Dict[str, Mapping[str, Any]] = {}
    latest_ts: Dict[str, str] = {}
    for snapshot in snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        ts = str(snapshot.get("timestamp_utc") or "")
        if not icao:
            continue
        if ts >= latest_ts.get(icao, ""):
            latest[icao] = snapshot
            latest_ts[icao] = ts
    return [latest[icao] for icao in sorted(latest)]


def _forecast_tmax(snapshot: Mapping[str, Any]) -> Optional[float]:
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    forecast = snapshot.get("forecast") if isinstance(snapshot.get("forecast"), dict) else {}
    for value in (weather_core.get("forecast_max_c"), forecast.get("final_max"), forecast.get("raw_forecast")):
        parsed = _safe_float(value)
        if parsed is not None:
            return parsed
    return None


def _ensemble_values(snapshot: Mapping[str, Any]) -> List[float]:
    models = snapshot.get("models") if isinstance(snapshot.get("models"), dict) else {}
    maxes = models.get("maxes") if isinstance(models.get("maxes"), dict) else {}
    values = [_safe_float(value) for value in maxes.values()]
    return [value for value in values if value is not None]


def build_probability_surfaces(snapshots: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    station_snapshots = _latest_by_station(snapshots)
    surfaces: List[Dict[str, Any]] = []
    for snapshot in station_snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        forecast_tmax = _forecast_tmax(snapshot)
        if not icao or forecast_tmax is None:
            continue
        calibration = load_normal_error_calibration(icao, target_local_date=str(snapshot.get("local_date") or ""))
        if calibration is None:
            mean_error = 0.0
            std_error = 1.5
            sample_size = 0
            method = "fallback"
        else:
            mean_error = calibration.mean_error_c
            std_error = calibration.std_error_c
            sample_size = calibration.sample_size
            method = calibration.method

        surface = build_normal_ensemble_surface(
            station=icao,
            forecast_tmax_c=forecast_tmax,
            calibration_mean_error_c=mean_error,
            calibration_std_error_c=std_error,
            calibration_sample_size=sample_size,
            calibration_method=method,
            ensemble_values=_ensemble_values(snapshot),
            bucket_rule="one_decimal_floor" if icao == "HKO" else "nearest_integer",
        )
        surfaces.append(
            {
                "icao": icao,
                "city": snapshot.get("city") or icao,
                "timestamp_utc": snapshot.get("timestamp_utc"),
                "local_date": snapshot.get("local_date"),
                "local_time": snapshot.get("local_time"),
                "surface": surface,
                "probability_rows": surface_to_rows(surface),
                "probability_summary": compact_probability_string(surface.probabilities),
            }
        )
    return surfaces


def write_csv(surfaces: List[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "timestamp_utc",
        "local_date",
        "local_time",
        "station",
        "bucket_c",
        "probability",
        "method",
        "forecast_tmax_c",
        "mean_true_tmax_c",
        "std_true_tmax_c",
        "calibration_sample_size",
        "calibration_method",
        "ensemble_count",
        "ensemble_spread_c",
        "bucket_rule",
        "lower_tail_probability",
        "upper_tail_probability",
        "decision_influence",
        "best_bucket_c",
        "best_probability",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in surfaces:
            for row in item["probability_rows"]:
                writer.writerow(
                    {
                        **{field: item.get(field, "") for field in ("icao", "city", "timestamp_utc", "local_date", "local_time")},
                        **row,
                    }
                )


def write_json(surfaces: List[Mapping[str, Any]], path: Path, source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "shadow_only",
        "source_path": str(source_path),
        "surfaces": [
            {
                "icao": item["icao"],
                "city": item["city"],
                "timestamp_utc": item["timestamp_utc"],
                "local_date": item["local_date"],
                "local_time": item["local_time"],
                "method": item["surface"].method,
                "forecast_tmax_c": item["surface"].forecast_tmax_c,
                "mean_true_tmax_c": item["surface"].mean_true_tmax_c,
                "std_true_tmax_c": item["surface"].std_true_tmax_c,
                "best_bucket_c": item["surface"].best_bucket,
                "best_probability": item["surface"].best_probability,
                "probabilities": item["surface"].probabilities,
                "calibration_sample_size": item["surface"].calibration_sample_size,
                "calibration_method": item["surface"].calibration_method,
                "ensemble_count": item["surface"].ensemble_count,
                "ensemble_spread_c": item["surface"].ensemble_spread_c,
                "bucket_rule": item["surface"].bucket_rule,
                "lower_tail_probability": item["surface"].lower_tail_probability,
                "upper_tail_probability": item["surface"].upper_tail_probability,
                "decision_influence": False,
            }
            for item in surfaces
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(surfaces: List[Mapping[str, Any]], path: Path, source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    lines = [
        "# Polymeteo 2.0 Bucket Probabilities Shadow",
        "",
        f"Generated: `{generated}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Source snapshot: `{source_path}`",
        "",
        "Method: normal historical forecast error plus active ensemble spread. This is a bridge to KDE, not the final 2.0 probability engine.",
        "",
        "| City | ICAO | Forecast | Mean true | Std | Best bucket | Probability surface | Calibration | Ensemble |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for item in surfaces:
        surface = item["surface"]
        best_p = surface.best_probability
        lines.append(
            "| {city} | `{icao}` | {forecast:.1f}C | {mean:.1f}C | {std:.2f} | {best}C {best_p:.1f}% | {summary} | {calibration} n={n} | {ensemble_count} models |".format(
                city=item.get("city") or item.get("icao"),
                icao=item.get("icao"),
                forecast=surface.forecast_tmax_c,
                mean=surface.mean_true_tmax_c,
                std=surface.std_true_tmax_c,
                best=surface.best_bucket,
                best_p=(best_p or 0.0) * 100,
                summary=item.get("probability_summary"),
                calibration=surface.calibration_method,
                n=surface.calibration_sample_size,
                ensemble_count=surface.ensemble_count,
            )
        )
    lines.extend(
        [
            "",
            "## Next Actions",
            "",
            "1. Compare these probabilities with market prices in a separate edge report.",
            "2. Add proper scoring to check whether bucket probabilities are honest.",
            "3. Replace/augment this normal bridge with KDE once Herbie/xarray expands the ensemble.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    source_path = args.snapshot or _latest_snapshot_path(args.snapshot_dir)
    if source_path is None:
        raise SystemExit(f"No snapshots found in {args.snapshot_dir}")

    surfaces = build_probability_surfaces(_load_snapshots(source_path))
    write_csv(surfaces, args.csv)
    write_json(surfaces, args.json, source_path)
    write_markdown(surfaces, args.markdown, source_path)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
