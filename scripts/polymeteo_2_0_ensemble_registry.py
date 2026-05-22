#!/usr/bin/env python3
from __future__ import annotations

"""Generate the Polymeteo 2.0 ensemble coverage report.

This is shadow-only infrastructure. It reads existing snapshots and writes
reports, but it does not feed live cards, decisions, or order logic.
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.ensemble_registry import (  # noqa: E402
    CANDIDATE_MODELS,
    coverage_status,
    expected_active_models,
    missing_expected_models,
    model_display_name,
    observed_model_values,
    source_passport_summary,
)
from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_ensemble_registry.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_ensemble_registry.json"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_ensemble_registry.md"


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


def _load_snapshots(paths: Iterable[Path]) -> Iterable[Mapping[str, Any]]:
    for path in paths:
        try:
            handle = path.open("r", encoding="utf-8")
        except OSError:
            continue
        with handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(payload, dict):
                    yield payload


def _model_stats(values: List[float]) -> Dict[str, Any]:
    if not values:
        return {"mean": None, "min": None, "max": None}
    return {
        "mean": round(sum(values) / len(values), 3),
        "min": round(min(values), 3),
        "max": round(max(values), 3),
    }


def build_registry_rows(snapshots: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    station_models: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    station_city: Dict[str, str] = {}
    station_latest_ts: Dict[str, str] = {}
    station_snapshot_count: Dict[str, int] = defaultdict(int)

    for snapshot in snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        if not icao:
            continue
        station_snapshot_count[icao] += 1
        city = str(snapshot.get("city") or "")
        if city:
            station_city[icao] = city
        ts = str(snapshot.get("timestamp_utc") or "")
        if ts and ts >= station_latest_ts.get(icao, ""):
            station_latest_ts[icao] = ts
        for model_id, value in observed_model_values(snapshot).items():
            station_models[icao][model_id].append(value)

    rows: List[Dict[str, Any]] = []
    for icao in sorted(set(station_snapshot_count) | set(station_models)):
        observed = sorted(station_models.get(icao, {}).keys())
        expected = expected_active_models(icao)
        passport = source_passport_summary(icao)
        missing = missing_expected_models(icao, observed)
        model_stats = {
            model_id: _model_stats(values)
            for model_id, values in sorted(station_models.get(icao, {}).items())
        }
        rows.append(
            {
                "icao": icao,
                "city": station_city.get(icao, ""),
                "snapshot_count": station_snapshot_count.get(icao, 0),
                "latest_timestamp_utc": station_latest_ts.get(icao, ""),
                "expected_active_count": len(expected),
                "observed_active_count": len([model for model in observed if model in expected]),
                "observed_total_count": len(observed),
                "coverage_status": coverage_status(icao, observed),
                "expected_active_models": ",".join(expected),
                "source_passport_region": passport.get("region", ""),
                "source_passport_status": passport.get("status", ""),
                "open_meteo_expansion_models": ",".join(passport.get("open_meteo_expansion_models") or []),
                "commercial_sanity_sources": ",".join(passport.get("commercial_sanity_sources") or []),
                "actual_sources": "; ".join(passport.get("actual_sources") or []),
                "observed_models": ",".join(observed),
                "missing_expected_models": ",".join(missing),
                "candidate_models": ",".join(CANDIDATE_MODELS),
                "model_stats": model_stats,
            }
        )
    return rows


def write_csv(rows: List[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "snapshot_count",
        "latest_timestamp_utc",
        "coverage_status",
        "expected_active_count",
        "observed_active_count",
        "observed_total_count",
        "expected_active_models",
        "source_passport_region",
        "source_passport_status",
        "open_meteo_expansion_models",
        "commercial_sanity_sources",
        "observed_models",
        "missing_expected_models",
        "candidate_models",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(rows: List[Mapping[str, Any]], path: Path, source_paths: List[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_paths": [str(path) for path in source_paths],
        "active_global_models": expected_active_models(""),
        "candidate_models": list(CANDIDATE_MODELS),
        "rows": rows,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _display_models(model_csv: str) -> str:
    models = [model for model in str(model_csv or "").split(",") if model]
    if not models:
        return "—"
    return ", ".join(model_display_name(model) for model in models)


def write_markdown(rows: List[Mapping[str, Any]], path: Path, source_paths: List[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    complete = sum(1 for row in rows if row.get("coverage_status") == "complete")
    partial = sum(1 for row in rows if row.get("coverage_status") == "partial")
    empty = sum(1 for row in rows if row.get("coverage_status") == "empty")

    lines = [
        "# Polymeteo 2.0 Ensemble Registry",
        "",
        f"Generated: `{generated}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        "## Summary",
        "",
        f"- Stations scanned: **{len(rows)}**",
        f"- Complete active model coverage: **{complete}**",
        f"- Partial active model coverage: **{partial}**",
        f"- Empty active model coverage: **{empty}**",
        f"- Source snapshots: `{', '.join(str(path) for path in source_paths)}`",
        "",
        "## Active Models",
        "",
        "- Global baseline: GFS, ECMWF IFS, ICON",
        "- Regional additions: JMA MSM for Tokyo/RJTT, CMA GRAPES for Shanghai/ZSPD",
        "- Expansion candidates: GEFS, ECMWF AIFS single, ECMWF AIFS ensemble, HRRR, RAP, Meteoblue multimodel",
        "- Source passport: active actual source, Open-Meteo expansion stack, commercial sanity blend, and regional priorities.",
        "",
        "## City Coverage",
        "",
        "| City | ICAO | Status | Region | Active observed | Expected | Missing | Expansion |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {city} | `{icao}` | {status} | {region} | {observed} | {expected} | {missing} | {expansion} |".format(
                city=row.get("city") or row.get("icao"),
                icao=row.get("icao"),
                status=row.get("coverage_status"),
                region=row.get("source_passport_region") or "",
                observed=_display_models(str(row.get("observed_models") or "")),
                expected=_display_models(str(row.get("expected_active_models") or "")),
                missing=_display_models(str(row.get("missing_expected_models") or "")),
                expansion=_display_models(str(row.get("open_meteo_expansion_models") or "")),
            )
        )

    lines.extend(
        [
            "",
            "## Next Actions",
            "",
            "1. Keep this registry as the source of truth for active/candidate forecast models.",
            "2. Add Herbie/xarray extraction in shadow mode and append candidate model Tmax rows.",
            "3. Build bucket probability surfaces from active model spread plus historical forecast error.",
            "4. Score those probabilities before any Kelly sizing or execution work.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", action="append", type=Path, help="Snapshot JSONL path. Defaults to latest.")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    source_paths = args.snapshot or []
    if not source_paths:
        latest = _latest_snapshot_path(args.snapshot_dir)
        if latest is None:
            raise SystemExit(f"No snapshots found in {args.snapshot_dir}")
        source_paths = [latest]

    rows = build_registry_rows(_load_snapshots(source_paths))
    write_csv(rows, args.csv)
    write_json(rows, args.json, source_paths)
    write_markdown(rows, args.markdown, source_paths)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
