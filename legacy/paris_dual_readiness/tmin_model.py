"""Tmin archive extension and calibration helpers for Paris dual readiness."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean, pstdev
from typing import Any, Dict, List, Sequence, Tuple

from legacy.project_paris_tmin_market import AsosObservation, build_tmin_archive

from legacy.paris_dual_readiness.calendar import season_for_month
from legacy.paris_dual_readiness.io_format import _safe_float, fmt, present_floats, top_counter
from legacy.paris_dual_readiness.model_metrics import error_metrics


def build_tmin_archive_extended(tmin_rows: Sequence[Dict[str, Any]], lfpg_observations: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    lfpg_archive = build_tmin_archive(lfpg_observations)
    lfpg_by_date = {str(row.get("market_date") or ""): row for row in lfpg_archive}
    output: List[Dict[str, Any]] = []
    for row in tmin_rows:
        item = dict(row)
        support = lfpg_by_date.get(str(row.get("market_date") or ""), {})
        tmin = _safe_float(item.get("tmin_c"))
        lfpg = _safe_float(support.get("tmin_c"))
        item["tmin_lfpg"] = fmt(lfpg, 2)
        item["lfpg_lfpb_delta"] = fmt(lfpg - tmin, 2) if lfpg is not None and tmin is not None else ""
        coverage = _safe_float(item.get("coverage_rate"))
        item["low_coverage_flag"] = "true" if coverage is not None and coverage < 0.75 else "false"
        item["calibration_use"] = "no_low_coverage" if item["low_coverage_flag"] == "true" else "yes"
        output.append(item)
    return output


def build_tmin_monthly_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date_text = str(row.get("market_date") or "")
        if len(date_text) >= 7:
            grouped[(date_text[5:7], str(row.get("night_type") or "unknown"))].append(row)
    return [
        {
            "month": month,
            "night_type": night_type,
            "night_count": len(subset),
            "avg_tmin": fmt(mean(present_floats(row.get("tmin_c") for row in subset)), 2),
            "avg_rcp": fmt(mean(present_floats(row.get("rcp_c") for row in subset)), 2),
            "complex_or_unknown_flag": "yes" if "unknown" in night_type.lower() or "cloud-unknown" in night_type.lower() else "no",
        }
        for (month, night_type), subset in sorted(grouped.items())
    ]


def build_tmin_rcp_seasonal_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date_text = str(row.get("market_date") or "")
        if len(date_text) >= 7:
            grouped[(season_for_month(int(date_text[5:7])), str(row.get("night_type") or "unknown"))].append(row)
    output = []
    for (season, night_type), subset in sorted(grouped.items()):
        values = present_floats(row.get("rcp_c") for row in subset)
        extreme = [row for row in subset if (_safe_float(row.get("rcp_c")) or -999) > 14]
        output.append(
            {
                "season": season,
                "night_type": night_type,
                "night_count": len(subset),
                "avg_rcp": fmt(mean(values) if values else None, 2),
                "std_rcp": fmt(pstdev(values) if len(values) > 1 else 0, 2),
                "extreme_rcp_gt14_count": len(extreme),
                "extreme_months": top_counter((row.get("market_date") or "")[5:7] for row in extreme),
            }
        )
    return output


def tmin_model_metrics(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = present_floats(row.get(f"{model}_error_forecast_minus_actual") for row in rows)
    return error_metrics(errors)
