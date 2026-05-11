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
from typing import Dict, Optional, Sequence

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
) -> Dict[str, object]:
    artifact = recalculate_model_weights(
        source_path=source_path,
        output_path=output_path,
        active_window_days=active_window_days,
        write=write_weights,
    )
    status = _status_for_artifact(artifact)
    report: Dict[str, object] = {
        "status": status,
        "source_path": str(source_path),
        "output_path": str(output_path),
        "report_path": str(report_path),
        "write_weights": write_weights,
        "active_window_days": active_window_days,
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
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = run_model_weight_recalibration(
        source_path=args.source,
        output_path=args.output,
        report_path=args.report,
        active_window_days=args.active_window_days,
        write_weights=not args.no_write,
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
