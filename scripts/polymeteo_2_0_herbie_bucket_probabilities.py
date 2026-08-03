#!/usr/bin/env python3
"""Build calibrated bucket probabilities from Herbie/GEFS Tmax shadow output.

This is a bridge layer: it combines the GEFS member Tmax distribution with the
existing historical forecast-error memory. It is shadow-only and must not
affect live BUY/WAIT/NO decisions.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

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


DEFAULT_HERBIE_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_tmax_shadow_latest.json"
DEFAULT_JSONL_PATH = BASE_DIR / "data" / "polymeteo2_herbie_bucket_probabilities.jsonl"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_latest.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_latest.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_latest.md"


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_payload(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def member_values_by_city_date(payload: Mapping[str, Any]) -> Dict[Tuple[str, str], List[float]]:
    values: Dict[Tuple[str, str], List[float]] = {}
    for row in payload.get("tmax_summary") or []:
        if not isinstance(row, dict):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        tmax_c = safe_float(row.get("tmax_c"))
        if not icao or not local_date or tmax_c is None:
            continue
        values.setdefault((icao, local_date), []).append(tmax_c)
    return values


def build_probability_surfaces(payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    generated_at = generated_now()
    member_values = member_values_by_city_date(payload)
    surfaces: List[Dict[str, Any]] = []

    for row in payload.get("ensemble_tmax_summary") or []:
        if not isinstance(row, dict):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        forecast_tmax = safe_float(row.get("tmax_p50_c"))
        if forecast_tmax is None:
            forecast_tmax = safe_float(row.get("tmax_mean_c"))
        if not icao or not local_date or forecast_tmax is None:
            continue

        calibration = load_normal_error_calibration(icao, target_local_date=local_date)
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

        ensemble_values = member_values.get((icao, local_date), [])
        surface = build_normal_ensemble_surface(
            station=icao,
            forecast_tmax_c=forecast_tmax,
            calibration_mean_error_c=mean_error,
            calibration_std_error_c=std_error,
            calibration_sample_size=sample_size,
            calibration_method=method,
            ensemble_values=ensemble_values,
            bucket_rule="one_decimal_floor" if icao == "HKO" else "nearest_integer",
        )
        surfaces.append(
            {
                "schema_version": 1,
                "generated_at_utc": generated_at,
                "mode": "shadow_only",
                "phase": "herbie_bucket_probabilities",
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": local_date,
                "cycle_utc": row.get("cycle_utc") or payload.get("cycle_utc"),
                "source_model_ids": payload.get("model_ids") or [],
                "source_member_count": row.get("member_count"),
                "source_tmax_p50_c": row.get("tmax_p50_c"),
                "source_tmax_mean_c": row.get("tmax_mean_c"),
                "source_tmax_p10_c": row.get("tmax_p10_c"),
                "source_tmax_p90_c": row.get("tmax_p90_c"),
                "source_tmax_min_c": row.get("tmax_min_c"),
                "source_tmax_max_c": row.get("tmax_max_c"),
                "source_tmax_spread_c": row.get("tmax_spread_c"),
                "source_bucket_votes": row.get("bucket_probabilities") or {},
                "member_tmax_values_c": [round(value, 3) for value in ensemble_values],
                "method": surface.method,
                "forecast_tmax_c": surface.forecast_tmax_c,
                "mean_true_tmax_c": surface.mean_true_tmax_c,
                "std_true_tmax_c": surface.std_true_tmax_c,
                "best_bucket_c": surface.best_bucket,
                "best_probability": surface.best_probability,
                "probabilities": surface.probabilities,
                "probability_summary": compact_probability_string(surface.probabilities),
                "calibration_sample_size": surface.calibration_sample_size,
                "calibration_method": surface.calibration_method,
                "ensemble_count": surface.ensemble_count,
                "ensemble_spread_c": surface.ensemble_spread_c,
                "bucket_rule": surface.bucket_rule,
                "lower_tail_probability": surface.lower_tail_probability,
                "upper_tail_probability": surface.upper_tail_probability,
                "decision_influence": False,
                "probability_rows": surface_to_rows(surface),
            }
        )
    return surfaces


def write_json(surfaces: Sequence[Mapping[str, Any]], path: Path, source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "source_path": str(source_path),
        "surfaces": list(surfaces),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(surfaces: Iterable[Mapping[str, Any]], path: Path) -> None:
    rows = list(surfaces)
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_csv(surfaces: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "generated_at_utc",
        "icao",
        "city",
        "local_date",
        "cycle_utc",
        "bucket_c",
        "probability",
        "best_bucket_c",
        "best_probability",
        "forecast_tmax_c",
        "mean_true_tmax_c",
        "std_true_tmax_c",
        "calibration_sample_size",
        "calibration_method",
        "ensemble_count",
        "ensemble_spread_c",
        "source_tmax_p50_c",
        "source_tmax_min_c",
        "source_tmax_max_c",
        "source_bucket_votes",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in surfaces:
            base = {field: item.get(field, "") for field in fields}
            base["source_bucket_votes"] = json.dumps(item.get("source_bucket_votes") or {}, ensure_ascii=False, sort_keys=True)
            for row in item.get("probability_rows") or []:
                writer.writerow(
                    {
                        **base,
                        "bucket_c": row.get("bucket_c"),
                        "probability": row.get("probability"),
                    }
                )


def write_markdown(surfaces: Sequence[Mapping[str, Any]], path: Path, source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Polymeteo 2.0 Herbie Bucket Probabilities",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Source Herbie Tmax: `{source_path}`",
        "",
        "Method: GEFS member Tmax + historical forecast-error bridge. This is calibrated enough for study, not for live execution.",
        "",
        "| City | Date | GEFS P50 | GEFS range | Calibrated mean | Std | Best bucket | Probability surface | Calibration |",
        "|---|---|---:|---|---:|---:|---:|---|---|",
    ]
    for item in surfaces:
        best_p = safe_float(item.get("best_probability")) or 0.0
        lines.append(
            "| {city} | {date} | {p50}C | {lo}C to {hi}C | {mean}C | {std} | {best}C {best_p:.1f}% | {summary} | {cal} n={n} |".format(
                city=item.get("city") or item.get("icao"),
                date=item.get("local_date"),
                p50=item.get("source_tmax_p50_c"),
                lo=item.get("source_tmax_min_c"),
                hi=item.get("source_tmax_max_c"),
                mean=item.get("mean_true_tmax_c"),
                std=item.get("std_true_tmax_c"),
                best=item.get("best_bucket_c"),
                best_p=best_p * 100.0,
                summary=item.get("probability_summary"),
                cal=item.get("calibration_method"),
                n=item.get("calibration_sample_size"),
            )
        )
    lines.extend(
        [
            "",
            "## Reading This",
            "",
            "- GEFS P50/range is the raw model ensemble view.",
            "- Calibrated mean/std adds our historical forecast-error memory.",
            "- Probability surface is still shadow-only until scored against closeout truth.",
            "",
            "## Next Actions",
            "",
            "1. Score these surfaces against WU/METAR closeout.",
            "2. Compare calibrated probabilities with Polymarket prices in a separate edge layer.",
            "3. Increase GEFS members only after runtime and scoring stay stable.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_herbie_bucket_probabilities(
    *,
    herbie_json: Path = DEFAULT_HERBIE_JSON,
    jsonl_path: Path = DEFAULT_JSONL_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    markdown_path: Path = DEFAULT_MD_PATH,
) -> Dict[str, Any]:
    payload = load_payload(herbie_json)
    surfaces = build_probability_surfaces(payload)
    if not surfaces:
        return {
            "status": "no_data",
            "surface_count": 0,
            "source_path": str(herbie_json),
            "markdown_path": str(markdown_path),
            "csv_path": str(csv_path),
            "json_path": str(json_path),
            "jsonl_path": str(jsonl_path),
            "skipped_writes": True,
        }
    write_json(surfaces, json_path, herbie_json)
    write_csv(surfaces, csv_path)
    write_markdown(surfaces, markdown_path, herbie_json)
    write_jsonl(surfaces, jsonl_path)
    return {
        "status": "ok",
        "surface_count": len(surfaces),
        "source_path": str(herbie_json),
        "markdown_path": str(markdown_path),
        "csv_path": str(csv_path),
        "json_path": str(json_path),
        "jsonl_path": str(jsonl_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--herbie-json", type=Path, default=DEFAULT_HERBIE_JSON)
    parser.add_argument("--jsonl", type=Path, default=DEFAULT_JSONL_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    run_herbie_bucket_probabilities(
        herbie_json=args.herbie_json,
        jsonl_path=args.jsonl,
        json_path=args.json,
        csv_path=args.csv,
        markdown_path=args.markdown,
    )
    print(args.markdown)
    print(args.csv)
    print(args.json)
    print(args.jsonl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
