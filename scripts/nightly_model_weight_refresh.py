#!/usr/bin/env python3
from __future__ import annotations

"""Mandatory nightly model-weight refresh contract.

This job recalibrates dynamic model-family weights, then immediately runs the
operator audit that proves every runtime city has a usable weight record.  It is
read-only with respect to trading: no orders, no live flags.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.ensemble_operator_audit import run_ensemble_operator_audit  # noqa: E402
from scripts.recalibrate_weights import run_model_weight_recalibration  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "nightly_model_weight_refresh.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "nightly_model_weight_refresh.md"


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def refresh_status(recalibration: Dict[str, Any], audit: Dict[str, Any]) -> tuple[str, list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    summary = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
    runtime_cities = int(summary.get("runtime_city_count") or 0)
    weighted = int(summary.get("dynamic_weighted_cities") or 0)
    missing = int(summary.get("dynamic_missing_cities") or 0)
    fallback = int(summary.get("dynamic_fallback_cities") or 0)
    stale = int(summary.get("runtime_stale_cities") or 0)

    if runtime_cities <= 0:
        blockers.append("no_runtime_cities")
    if missing:
        blockers.append(f"dynamic_weights_missing:{missing}")
    if fallback:
        warnings.append(f"dynamic_weights_fallback:{fallback}")
    if weighted + fallback < runtime_cities:
        blockers.append(f"dynamic_weight_coverage_incomplete:{weighted + fallback}/{runtime_cities}")
    if stale:
        blockers.append(f"runtime_stale_cities:{stale}")
    if str(recalibration.get("status") or "") not in {"weights_ready", "fallback_only", "no_model_level_history"}:
        blockers.append(f"recalibration_status_unexpected:{recalibration.get('status')}")
    return ("pass" if not blockers else "block", blockers, warnings)


def render_markdown(payload: Dict[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# Nightly Model Weight Refresh",
        "",
        f"Status: **{payload.get('status')}**",
        "",
        "Mode: **read-only**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Runtime cities: **{summary.get('runtime_city_count')}**",
        f"- Dynamic weighted cities: **{summary.get('dynamic_weighted_cities')}**",
        f"- Dynamic fallback cities: **{summary.get('dynamic_fallback_cities')}**",
        f"- Dynamic missing cities: **{summary.get('dynamic_missing_cities')}**",
        f"- Runtime stale cities: **{summary.get('runtime_stale_cities')}**",
        f"- Blockers: **{', '.join(payload.get('blockers') or []) or 'none'}**",
        f"- Warnings: **{', '.join(payload.get('warnings') or []) or 'none'}**",
        "",
        "## Artifacts",
        "",
        f"- Recalibration: `{payload.get('recalibration_report')}`",
        f"- Ensemble audit: `{payload.get('ensemble_audit_report')}`",
    ]
    return "\n".join(lines).rstrip() + "\n"


def run_nightly_model_weight_refresh(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    write_weights: bool = True,
) -> Dict[str, Any]:
    recalibration = run_model_weight_recalibration(
        write_weights=write_weights,
        include_runtime_stations=True,
    )
    audit = run_ensemble_operator_audit()
    status, blockers, warnings = refresh_status(recalibration, audit)
    summary = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
    payload: Dict[str, Any] = {
        "schema_version": 1,
        "mode": "nightly_model_weight_refresh_read_only",
        "status": status,
        "blockers": blockers,
        "warnings": warnings,
        "summary": summary,
        "recalibration_status": recalibration.get("status"),
        "recalibration_report": recalibration.get("report_path"),
        "ensemble_audit_report": str(BASE_DIR / "reports" / "analysis" / "ensemble_operator_audit.md"),
    }
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh and audit dynamic model weights for all runtime cities.")
    parser.add_argument("--no-write", action="store_true", help="Run recalibration without writing model_weights.json.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    payload = run_nightly_model_weight_refresh(write_weights=not args.no_write)
    summary = payload.get("summary") or {}
    print(
        "nightly_model_weight_refresh "
        f"status={payload.get('status')} "
        f"cities={summary.get('runtime_city_count')} "
        f"weighted={summary.get('dynamic_weighted_cities')} "
        f"fallback={summary.get('dynamic_fallback_cities')} "
        f"missing={summary.get('dynamic_missing_cities')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if payload.get("status") == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
