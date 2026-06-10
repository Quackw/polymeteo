"""Shared model calibration metrics for Paris dual readiness."""

from __future__ import annotations

import math
from statistics import mean
from typing import Any, Dict, Sequence

from legacy.paris_dual_readiness.io_format import present_floats


def error_metrics(errors: Sequence[float]) -> Dict[str, Any]:
    if not errors:
        return {"n": 0, "mae": "", "bias": "", "rmse": "", "hit_rate_1c": "", "hit_rate_05c": ""}
    abs_errors = [abs(value) for value in errors]
    return {
        "n": len(errors),
        "mae": round(mean(abs_errors), 3),
        "bias": round(mean(errors), 3),
        "rmse": round(math.sqrt(mean(value * value for value in errors)), 3),
        "hit_rate_1c": round(sum(1 for value in errors if abs(value) <= 1) / len(errors), 4),
        "hit_rate_05c": round(sum(1 for value in errors if abs(value) <= 0.5) / len(errors), 4),
    }


def model_metrics(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = present_floats(row.get(f"error_{model}") for row in rows)
    return error_metrics(errors)


def choose_best_model(gfs: Dict[str, Any], ecmwf: Dict[str, Any]) -> str:
    if not gfs.get("n") and not ecmwf.get("n"):
        return "NO_MODEL"
    if not ecmwf.get("n"):
        return "GFS_ONLY_SHADOW"
    if not gfs.get("n"):
        return "ECMWF_ONLY_SHADOW"
    gap = float(gfs.get("mae") or 0) - float(ecmwf.get("mae") or 0)
    if abs(gap) <= 0.15:
        return "WEIGHTED_CONSENSUS_SHADOW"
    return "ECMWF_PRIMARY_SHADOW" if gap > 0 else "GFS_PRIMARY_SHADOW"


def metric_line(label: str, metrics: Dict[str, Any]) -> str:
    return (
        f"| {label} | {metrics.get('n', 0)} | {metrics.get('mae', '')} | {metrics.get('bias', '')} | "
        f"{metrics.get('rmse', '')} | {metrics.get('hit_rate_1c', '')} | {metrics.get('hit_rate_05c', '')} |"
    )
