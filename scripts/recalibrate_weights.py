#!/usr/bin/env python3
from __future__ import annotations

"""
Nightly shadow recalibration for dynamic model-family weights.

The job reads source verification history, computes inverse-error weights, and
writes `data/model_weights.json`. It is safe when model-level history is absent:
the artifact is still valid and the forecast engine can keep using fallback
Primary + Backup logic.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_model_performance_analyzer import DEFAULT_SOURCE_VERIFICATION_PATH
from evidence.project_model_weighting_engine import (
    DEFAULT_ACTIVE_WINDOW_DAYS,
    DEFAULT_MODEL_WEIGHTS_PATH,
    recalculate_model_weights,
)
from project_paths import BASE_DIR


DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "model_weights_recalibration_latest.json"
DEFAULT_RUNTIME_STATE_PATH = BASE_DIR / "runtime" / "polymeteo_minute_state.json"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def active_runtime_stations(path: Path = DEFAULT_RUNTIME_STATE_PATH) -> Sequence[str]:
    payload = _read_json(path, {})
    cities = payload.get("cities") if isinstance(payload.get("cities"), dict) else {}
    return sorted(str(icao).upper() for icao in cities if str(icao).strip())


def ensure_target_station_records(artifact: Dict[str, object], target_icaos: Iterable[str]) -> None:
    stations = artifact.setdefault("stations", {})
    if not isinstance(stations, dict):
        artifact["stations"] = {}
        stations = artifact["stations"]
    added = 0
    for raw_icao in sorted({str(item).strip().upper() for item in target_icaos if str(item).strip()}):
        if raw_icao in stations:
            continue
        stations[raw_icao] = {
            "icao": raw_icao,
            "active_window_days": artifact.get("active_window_days"),
            "weights": {},
            "weight_sum": 0.0,
            "fallback_required": True,
            "quality_flag": "fallback_primary_backup",
            "reason_codes": ["runtime_city_without_model_level_history"],
            "model_count": 0,
            "models": {},
        }
        added += 1
    artifact["station_count"] = len(stations)
    artifact["fallback_station_count"] = sum(
        1 for item in stations.values() if isinstance(item, dict) and item.get("fallback_required")
    )
    artifact["runtime_target_station_count"] = len({str(item).strip().upper() for item in target_icaos if str(item).strip()})
    artifact["runtime_target_fallback_added"] = added


def _status_for_artifact(artifact: Dict[str, object]) -> str:
    station_count = int(artifact.get("station_count") or 0)
    fallback_count = int(artifact.get("fallback_station_count") or 0)
    if station_count <= 0:
        return "no_model_level_history"
    if fallback_count >= station_count:
        return "fallback_only"
    return "weights_ready"


def run_model_weight_recalibration(
    *,
    source_path: Path = DEFAULT_SOURCE_VERIFICATION_PATH,
    output_path: Path = DEFAULT_MODEL_WEIGHTS_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    active_window_days: int = DEFAULT_ACTIVE_WINDOW_DAYS,
    write_weights: bool = True,
    include_runtime_stations: bool = False,
    runtime_state_path: Path = DEFAULT_RUNTIME_STATE_PATH,
) -> Dict[str, object]:
    artifact = recalculate_model_weights(
        source_path=source_path,
        output_path=output_path,
        active_window_days=active_window_days,
        write=False,
    )
    if include_runtime_stations:
        ensure_target_station_records(artifact, active_runtime_stations(runtime_state_path))
    if write_weights:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        artifact["output_path"] = str(output_path)
    status = _status_for_artifact(artifact)
    report: Dict[str, object] = {
        "status": status,
        "source_path": str(source_path),
        "output_path": str(output_path),
        "report_path": str(report_path),
        "write_weights": write_weights,
        "active_window_days": active_window_days,
        "include_runtime_stations": include_runtime_stations,
        "runtime_target_station_count": artifact.get("runtime_target_station_count", 0),
        "runtime_target_fallback_added": artifact.get("runtime_target_fallback_added", 0),
        "station_count": artifact.get("station_count", 0),
        "fallback_station_count": artifact.get("fallback_station_count", 0),
        "source_summary_as_of_utc": artifact.get("source_summary_as_of_utc", ""),
        "model_weights_version": artifact.get("version", ""),
        "stations": {
            icao: {
                "model_count": payload.get("model_count"),
                "fallback_required": payload.get("fallback_required"),
                "quality_flag": payload.get("quality_flag"),
                "reason_codes": payload.get("reason_codes") or [],
                "weight_sum": payload.get("weight_sum"),
            }
            for icao, payload in sorted((artifact.get("stations") or {}).items())
            if isinstance(payload, dict)
        },
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recalibrate shadow model-family weights from source verification history.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE_VERIFICATION_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_MODEL_WEIGHTS_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--active-window-days", type=int, default=DEFAULT_ACTIVE_WINDOW_DAYS)
    parser.add_argument("--no-write", action="store_true", help="Build report without writing model_weights.json.")
    parser.add_argument(
        "--skip-runtime-stations",
        action="store_true",
        help="Do not add currently tracked runtime cities as fallback weight records.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = run_model_weight_recalibration(
        source_path=args.source,
        output_path=args.output,
        report_path=args.report,
        active_window_days=args.active_window_days,
        write_weights=not args.no_write,
        include_runtime_stations=not args.skip_runtime_stations,
    )
    print(
        "recalibrate_weights "
        f"status={report['status']} stations={report['station_count']} "
        f"fallback={report['fallback_station_count']} output={args.output}"
    )
    print(f"report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
