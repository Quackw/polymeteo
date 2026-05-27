from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: LLBG archive-vs-model consensus benchmark, shadow-only.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


DAILY_MAX_RECONSTRUCTION_PATH = Path("reports/analysis/llbg_daily_max_reconstruction.csv")
MAX_TIMELINE_PATH = Path("reports/analysis/llbg_max_timeline.csv")
ALERT_LAG_METRICS_PATH = Path("reports/analysis/llbg_alert_lag_metrics.csv")
FORECAST_HISTORY_PATH = Path("forecast_history.json")
ECMWF_SINGLE_PATH = Path("reports/analysis/ecmwf_aifs_single_comparison.csv")
ECMWF_ENS_PATH = Path("reports/analysis/ecmwf_aifs_ens_comparison.csv")
MODEL_SIGNAL_LAYER_PATH = Path("reports/analysis/model_signal_layer.csv")

BENCHMARK_PANEL_PATH = Path("reports/analysis/llbg_consensus_benchmark.csv")
BENCHMARK_REPORT_PATH = Path("reports/analysis/llbg_consensus_benchmark.md")
LAYER_SCORECARD_PATH = Path("reports/analysis/llbg_layer_scorecard.csv")
PEAK_TIMING_COMPARE_PATH = Path("reports/analysis/llbg_peak_timing_compare.csv")
CONSENSUS_RECOMMENDATION_PATH = Path("reports/analysis/llbg_consensus_recommendation.md")

ARCHIVE_START = "2023-01-01"
ARCHIVE_END = "2025-12-31"


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Optional[float], digits: int = 3) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _same_integer_bucket(actual: Optional[float], predicted: Optional[float]) -> bool:
    if actual is None or predicted is None:
        return False
    return int(math.floor(actual + 0.5)) == int(math.floor(predicted + 0.5))


def _mean(values: Sequence[float]) -> Optional[float]:
    clean = [value for value in values if math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def _rmse(errors: Sequence[float]) -> Optional[float]:
    clean = [value for value in errors if math.isfinite(value)]
    if not clean:
        return None
    return math.sqrt(sum(value * value for value in clean) / len(clean))


def _calibration_slope(actuals: Sequence[float], predictions: Sequence[float]) -> Optional[float]:
    pairs = [(actual, pred) for actual, pred in zip(actuals, predictions) if math.isfinite(actual) and math.isfinite(pred)]
    if len(pairs) < 2:
        return None
    actual_values = [pair[0] for pair in pairs]
    pred_values = [pair[1] for pair in pairs]
    pred_mean = sum(pred_values) / len(pred_values)
    actual_mean = sum(actual_values) / len(actual_values)
    denominator = sum((pred - pred_mean) ** 2 for pred in pred_values)
    if abs(denominator) < 1e-9:
        return None
    numerator = sum((pred - pred_mean) * (actual - actual_mean) for actual, pred in pairs)
    return numerator / denominator


def _corr(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    pairs = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y)]
    if len(pairs) < 3:
        return None
    x_values = [pair[0] for pair in pairs]
    y_values = [pair[1] for pair in pairs]
    x_mean = sum(x_values) / len(x_values)
    y_mean = sum(y_values) / len(y_values)
    numerator = sum((x - x_mean) * (y - y_mean) for x, y in pairs)
    x_den = math.sqrt(sum((x - x_mean) ** 2 for x in x_values))
    y_den = math.sqrt(sum((y - y_mean) ** 2 for y in y_values))
    if x_den == 0 or y_den == 0:
        return None
    return numerator / (x_den * y_den)


def _parse_hour(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if "T" in text:
        try:
            return datetime.fromisoformat(text).hour
        except ValueError:
            return None
    if ":" in text:
        try:
            return int(text.split(":", 1)[0])
        except ValueError:
            return None
    return None


def _is_boundary_from_row(row: Dict[str, Any]) -> bool:
    status = _clean(row.get("boundary_risk_status")).lower()
    if status in {"high", "medium"}:
        return True
    peak_hour = _parse_hour(row.get("actual_peak_local") or row.get("raw_peak_time_local"))
    return peak_hour in {0, 1, 22, 23}


def _average(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [value for value in values if value is not None and math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def load_archive_panel_rows(repo_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    timeline_by_day = {
        _clean(row.get("local_date")): row
        for row in _read_csv_rows(repo_root / MAX_TIMELINE_PATH)
        if _clean(row.get("local_date"))
    }
    for row in _read_csv_rows(repo_root / DAILY_MAX_RECONSTRUCTION_PATH):
        local_date = _clean(row.get("local_date"))
        if not local_date:
            continue
        if local_date < ARCHIVE_START or local_date > ARCHIVE_END:
            continue
        timeline = timeline_by_day.get(local_date, {})
        raw_max = _safe_float(row.get("raw_max_c"))
        max_preserving = _safe_float(row.get("max_preserving_max_c"))
        last_valid = _safe_float(row.get("last_valid_max_c"))
        hybrid = _safe_float(row.get("hybrid_max_c"))
        rows.append(
            {
                "section": "archive_reconstruction",
                "local_date": local_date,
                "actual_daymax_c": _round(raw_max, 1),
                "actual_source": "LLBG_archive_raw_observation",
                "raw_archive_max_c": _round(raw_max, 1),
                "raw_archive_peak_time_local": _clean(row.get("raw_max_time_local")),
                "max_preserving_max_c": _round(max_preserving, 1),
                "last_valid_max_c": _round(last_valid, 1),
                "hybrid_max_c": _round(hybrid, 1),
                "max_preserving_peak_time_local": _clean(timeline.get("max_preserving_peak_time_local")),
                "last_valid_peak_time_local": _clean(timeline.get("last_valid_peak_time_local")),
                "hybrid_peak_time_local": _clean(timeline.get("hybrid_peak_time_local")),
                "boundary_day": _clean(timeline.get("boundary_sensitivity")) == "True",
                "conflict_flagged": int(float(row.get("conflict_count") or 0)) > 0,
                "bucket_policy_sensitive": _clean(row.get("last_valid_lost_daily_max")) == "True",
                "direct_archive_overlap": True,
                "notes": "archive actuals window; no model forecast is joined to these dates in this panel",
            }
        )
    return rows


def _load_forecast_history(repo_root: Path) -> Dict[str, Dict[str, Any]]:
    path = repo_root / FORECAST_HISTORY_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    output: Dict[str, Dict[str, Any]] = {}
    for row in data.get("LLBG", []):
        local_date = _clean(row.get("date"))
        actual = _safe_float(row.get("real_max"))
        predicted = _safe_float(row.get("predicted_max"))
        if not local_date or actual is None:
            continue
        model_maxes = row.get("model_maxes") if isinstance(row.get("model_maxes"), dict) else {}
        gfs = _safe_float(model_maxes.get("gfs_seamless"))
        ecmwf_ifs = _safe_float(model_maxes.get("ecmwf_ifs025"))
        icon = _safe_float(model_maxes.get("icon_seamless"))
        model_avg = _average([gfs, ecmwf_ifs, icon])
        output[local_date] = {
            "section": "operational_runtime",
            "local_date": local_date,
            "actual_daymax_c": _round(actual, 1),
            "actual_source": "forecast_history_real_max",
            "current_runtime_forecast_c": _round(predicted, 2),
            "runtime_model_avg_c": _round(model_avg, 2),
            "gfs_seamless_c": _round(gfs, 2),
            "ecmwf_ifs025_c": _round(ecmwf_ifs, 2),
            "icon_seamless_c": _round(icon, 2),
            "runtime_confidence": _clean(row.get("confidence")),
            "boundary_day": _is_boundary_from_row(row),
            "actual_peak_local": _clean(row.get("actual_peak_local")),
            "direct_archive_overlap": False,
            "notes": "2026 operational runtime history; not date-matched with 2023-2025 archive",
        }
    return output


def _load_ecmwf_shadow_rows(repo_root: Path) -> Dict[str, Dict[str, Any]]:
    rows: Dict[str, Dict[str, Any]] = {}
    for row in _read_csv_rows(repo_root / ECMWF_SINGLE_PATH):
        if _clean(row.get("icao")) != "LLBG":
            continue
        local_date = _clean(row.get("local_date"))
        if not local_date:
            continue
        actual = _safe_float(row.get("actual_daymax_c"))
        rows.setdefault(
            local_date,
            {
                "section": "operational_shadow",
                "local_date": local_date,
                "actual_daymax_c": _round(actual, 1),
                "actual_source": "ecmwf_shadow_actual_daymax",
                "direct_archive_overlap": False,
                "notes": "2026 ECMWF shadow; not date-matched with 2023-2025 archive",
            },
        )
        rows[local_date].update(
            {
                "aifs_single_dailymax_c": _round(_safe_float(row.get("aifs_single_dailymax_c")), 2),
                "aifs_single_error_c": _round(_safe_float(row.get("aifs_single_error_c")), 2),
                "internal_forecast_from_ecmwf_window_c": _round(_safe_float(row.get("internal_forecast_max_c")), 2),
                "existing_ecmwf_ifs025_from_ecmwf_window_c": _round(_safe_float(row.get("existing_ecmwf_ifs025_c")), 2),
                "boundary_day": _clean(row.get("boundary_risk_status")).lower() in {"medium", "high"},
            }
        )
    for row in _read_csv_rows(repo_root / ECMWF_ENS_PATH):
        if _clean(row.get("icao")) != "LLBG":
            continue
        local_date = _clean(row.get("local_date"))
        if not local_date:
            continue
        actual = _safe_float(row.get("actual_daymax_c"))
        rows.setdefault(
            local_date,
            {
                "section": "operational_shadow",
                "local_date": local_date,
                "actual_daymax_c": _round(actual, 1),
                "actual_source": "ecmwf_shadow_actual_daymax",
                "direct_archive_overlap": False,
                "notes": "2026 ECMWF ENS shadow; not date-matched with 2023-2025 archive",
            },
        )
        rows[local_date].update(
            {
                "aifs_ens_control_dailymax_c": _round(_safe_float(row.get("aifs_ens_control_dailymax_c")), 2),
                "aifs_ens_mean_dailymax_c": _round(_safe_float(row.get("aifs_ens_mean_dailymax_c")), 2),
                "aifs_ens_spread_c": _round(_safe_float(row.get("aifs_ens_spread_c")), 2),
            }
        )
    return rows


def build_benchmark_panel_rows(repo_root: Path) -> List[Dict[str, Any]]:
    archive_rows = load_archive_panel_rows(repo_root)
    forecast_by_day = _load_forecast_history(repo_root)
    ecmwf_by_day = _load_ecmwf_shadow_rows(repo_root)
    operational_days = sorted(set(forecast_by_day) | set(ecmwf_by_day))
    operational_rows: List[Dict[str, Any]] = []
    for day in operational_days:
        merged: Dict[str, Any] = {}
        merged.update(ecmwf_by_day.get(day, {}))
        merged.update(forecast_by_day.get(day, {}))
        if not merged:
            continue
        actual = _safe_float(merged.get("actual_daymax_c"))
        if actual is None:
            actual = _safe_float(ecmwf_by_day.get(day, {}).get("actual_daymax_c"))
            merged["actual_daymax_c"] = _round(actual, 1)
        merged["section"] = "operational_shadow" if day in ecmwf_by_day else "operational_runtime"
        runtime_consensus = _average(
            [
                _safe_float(merged.get("gfs_seamless_c")),
                _safe_float(merged.get("ecmwf_ifs025_c")),
                _safe_float(merged.get("icon_seamless_c")),
            ]
        )
        internal_for_consensus = _safe_float(merged.get("current_runtime_forecast_c")) or _safe_float(
            merged.get("internal_forecast_from_ecmwf_window_c")
        )
        consensus_internal_aifs = _average(
            [
                internal_for_consensus,
                _safe_float(merged.get("aifs_single_dailymax_c")),
            ]
        )
        consensus_all = _average(
            [
                internal_for_consensus,
                _safe_float(merged.get("aifs_single_dailymax_c")),
                _safe_float(merged.get("aifs_ens_control_dailymax_c")),
                _safe_float(merged.get("aifs_ens_mean_dailymax_c")),
            ]
        )
        merged.update(
            {
                "consensus_runtime_models_c": _round(runtime_consensus, 2),
                "consensus_internal_aifs_c": _round(consensus_internal_aifs, 2),
                "consensus_all_available_c": _round(consensus_all, 2),
                "direct_archive_overlap": False,
            }
        )
        operational_rows.append(merged)
    return archive_rows + operational_rows


def _metric_row(
    layer: str,
    rows: Sequence[Dict[str, Any]],
    prediction_key: str,
    actual_key: str = "actual_daymax_c",
    confidence_key: Optional[str] = None,
    notes: str = "",
    layer_role: str = "prediction",
) -> Dict[str, Any]:
    pairs: List[Tuple[Dict[str, Any], float, float]] = []
    for row in rows:
        actual = _safe_float(row.get(actual_key))
        predicted = _safe_float(row.get(prediction_key))
        if actual is None or predicted is None:
            continue
        pairs.append((row, actual, predicted))
    errors = [predicted - actual for _, actual, predicted in pairs]
    abs_errors = [abs(error) for error in errors]
    actuals = [actual for _, actual, _ in pairs]
    predictions = [predicted for _, _, predicted in pairs]
    boundary_pairs = [(row, actual, pred) for row, actual, pred in pairs if row.get("boundary_day") is True or _clean(row.get("boundary_day")) == "True"]
    confidence_values: List[float] = []
    confidence_abs_errors: List[float] = []
    if confidence_key:
        for (row, _, _), abs_error in zip(pairs, abs_errors):
            confidence = _safe_float(row.get(confidence_key))
            if confidence is not None:
                confidence_values.append(confidence)
                confidence_abs_errors.append(abs_error)
    n = len(pairs)
    return {
        "layer": layer,
        "layer_role": layer_role,
        "n_days": n,
        "mae_c": _round(_mean(abs_errors), 3),
        "bias_c": _round(_mean(errors), 3),
        "rmse_c": _round(_rmse(errors), 3),
        "median_absolute_error_c": _round(float(median(abs_errors)) if abs_errors else None, 3),
        "daily_max_hit_rate": _round((sum(_same_integer_bucket(actual, pred) for _, actual, pred in pairs) / n) if n else None, 3),
        "boundary_day_n": len(boundary_pairs),
        "boundary_day_hit_rate": _round(
            (sum(_same_integer_bucket(actual, pred) for _, actual, pred in boundary_pairs) / len(boundary_pairs))
            if boundary_pairs
            else None,
            3,
        ),
        "calibration_slope": _round(_calibration_slope(actuals, predictions), 3),
        "confidence_vs_abs_error_corr": _round(_corr(confidence_values, confidence_abs_errors), 3),
        "conflict_rate_vs_archive": _round((sum(abs(error) > 0.5 for error in errors) / n) if n else None, 3),
        "direct_archive_overlap_days": sum(1 for row, _, _ in pairs if row.get("direct_archive_overlap") is True),
        "best_single_layer": "",
        "best_single_mae_c": "",
        "consensus_gain_over_best_single_mae_c": "",
        "verdict": _layer_verdict(layer, n, _mean(abs_errors)),
        "notes": notes,
    }


def _layer_verdict(layer: str, n: int, mae: Optional[float]) -> str:
    if layer == "archive_raw_truth":
        return "primary_reference_for_archive_actuals_and_timing"
    if layer in {"max_preserving_bucket", "hybrid_bucket"}:
        return "trusted_for_archive_max_detection"
    if layer == "last_valid_bucket":
        return "not_reliable_for_hard_max_or_alert_timing"
    if n == 0:
        return "not_available"
    if layer.startswith("consensus"):
        return "shadow_only_until_date_matched_uplift"
    if "aifs" in layer:
        return "shadow_only_support"
    if mae is not None and mae <= 0.5 and n >= 10:
        return "trusted_for_operational_trend_sample"
    return "support_only_small_sample"


def _score_with_gain(
    layer: str,
    rows: Sequence[Dict[str, Any]],
    prediction_key: str,
    base_layers: Sequence[Tuple[str, str]],
    notes: str,
) -> Dict[str, Any]:
    metric = _metric_row(layer, rows, prediction_key, notes=notes, layer_role="consensus")
    comparable_rows = [
        row
        for row in rows
        if _safe_float(row.get("actual_daymax_c")) is not None and _safe_float(row.get(prediction_key)) is not None
    ]
    best_name = ""
    best_mae: Optional[float] = None
    for base_name, base_key in base_layers:
        base_metric = _metric_row(base_name, comparable_rows, base_key)
        base_mae = _safe_float(base_metric.get("mae_c"))
        if base_mae is None:
            continue
        if best_mae is None or base_mae < best_mae:
            best_name = base_name
            best_mae = base_mae
    consensus_mae = _safe_float(metric.get("mae_c"))
    metric["best_single_layer"] = best_name
    metric["best_single_mae_c"] = _round(best_mae, 3)
    metric["consensus_gain_over_best_single_mae_c"] = _round(
        (best_mae - consensus_mae) if best_mae is not None and consensus_mae is not None else None,
        3,
    )
    return metric


def build_layer_scorecard_rows(panel_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    archive_rows = [row for row in panel_rows if row.get("section") == "archive_reconstruction"]
    operational_rows = [row for row in panel_rows if str(row.get("section", "")).startswith("operational")]
    rows: List[Dict[str, Any]] = [
        _metric_row(
            "archive_raw_truth",
            archive_rows,
            "raw_archive_max_c",
            notes="Raw airport archive is the benchmark actual for 2023-2025; it is not live settlement truth.",
            layer_role="reference",
        ),
        _metric_row(
            "max_preserving_bucket",
            archive_rows,
            "max_preserving_max_c",
            notes="Preserves intra-hour maximum and is safe for daily max reconstruction.",
            layer_role="archive_bucket",
        ),
        _metric_row(
            "last_valid_bucket",
            archive_rows,
            "last_valid_max_c",
            notes="Runtime-like hourly replay; can lose intra-hour peaks.",
            layer_role="archive_bucket",
        ),
        _metric_row(
            "hybrid_bucket",
            archive_rows,
            "hybrid_max_c",
            notes="Recommended archive feature policy: max-preserving temperature with latest support fields.",
            layer_role="archive_bucket",
        ),
        _metric_row(
            "current_runtime_forecast",
            operational_rows,
            "current_runtime_forecast_c",
            confidence_key="runtime_confidence",
            notes="Current forecast_history sample; no overlap with 2023-2025 archive.",
        ),
        _metric_row(
            "runtime_model_avg",
            operational_rows,
            "runtime_model_avg_c",
            notes="Average of runtime GFS/ECMWF/ICON maxes when present.",
        ),
        _metric_row("gfs_seamless", operational_rows, "gfs_seamless_c", notes="Runtime support model sample."),
        _metric_row("ecmwf_ifs025", operational_rows, "ecmwf_ifs025_c", notes="Runtime ECMWF IFS 0.25 support sample."),
        _metric_row("icon_seamless", operational_rows, "icon_seamless_c", notes="Runtime ICON support sample."),
        _metric_row("aifs_single", operational_rows, "aifs_single_dailymax_c", notes="ECMWF AIFS single shadow rows only."),
        _metric_row("aifs_ens_control", operational_rows, "aifs_ens_control_dailymax_c", notes="ECMWF AIFS ENS control shadow rows only."),
        _metric_row("aifs_ens_mean", operational_rows, "aifs_ens_mean_dailymax_c", notes="ECMWF AIFS ENS mean shadow rows only."),
        _score_with_gain(
            "consensus_runtime_models",
            operational_rows,
            "consensus_runtime_models_c",
            [("gfs_seamless", "gfs_seamless_c"), ("ecmwf_ifs025", "ecmwf_ifs025_c"), ("icon_seamless", "icon_seamless_c")],
            "Simple runtime model average; useful only if it beats the best constituent model.",
        ),
        _score_with_gain(
            "consensus_internal_aifs",
            operational_rows,
            "consensus_internal_aifs_c",
            [("current_runtime_forecast", "current_runtime_forecast_c"), ("aifs_single", "aifs_single_dailymax_c")],
            "Internal runtime + AIFS single average on overlap days.",
        ),
        _score_with_gain(
            "consensus_all_available",
            operational_rows,
            "consensus_all_available_c",
            [
                ("current_runtime_forecast", "current_runtime_forecast_c"),
                ("aifs_single", "aifs_single_dailymax_c"),
                ("aifs_ens_control", "aifs_ens_control_dailymax_c"),
                ("aifs_ens_mean", "aifs_ens_mean_dailymax_c"),
            ],
            "Average of all available operational/shadow forecasts on overlap days.",
        ),
    ]
    return rows


def build_peak_timing_compare_rows(repo_root: Path) -> List[Dict[str, Any]]:
    metric_by_policy = {
        _clean(row.get("policy")): row
        for row in _read_csv_rows(repo_root / ALERT_LAG_METRICS_PATH)
        if _clean(row.get("segment_type")) == "overall" and _clean(row.get("segment_value")) == "all"
    }
    archive_days = len([row for row in _read_csv_rows(repo_root / MAX_TIMELINE_PATH) if _clean(row.get("timeline_status")) == "ok"])
    rows: List[Dict[str, Any]] = [
        {
            "layer": "raw_archive_observation",
            "timing_source": "raw LLBG airport observations",
            "days": archive_days,
            "median_peak_timestamp_error_min": "0.0",
            "p90_abs_peak_timestamp_error_min": "0.0",
            "not_at_all_rate": "0.000",
            "boundary_sensitivity_rate": _round(_boundary_rate(repo_root), 3),
            "timing_verdict": "trusted_timing_reference",
            "notes": "Multiple observations inside the hour remain visible.",
        }
    ]
    for policy in ["max_preserving", "hybrid", "last_valid"]:
        metric = metric_by_policy.get(policy, {})
        rows.append(
            {
                "layer": f"{policy}_bucket",
                "timing_source": "hourly bucketed archive",
                "days": _clean(metric.get("days")),
                "median_peak_timestamp_error_min": _clean(metric.get("median_peak_timestamp_error_min")),
                "p90_abs_peak_timestamp_error_min": _clean(metric.get("p90_abs_peak_timestamp_error_min")),
                "not_at_all_rate": _clean(metric.get("not_at_all_rate")),
                "boundary_sensitivity_rate": _clean(metric.get("boundary_sensitivity_rate")),
                "timing_verdict": "safe_for_timing" if policy in {"max_preserving", "hybrid"} else "unsafe_for_hard_alert_timing",
                "notes": "Policy timing compared with raw archive peak timestamp.",
            }
        )
    rows.extend(
        [
            {
                "layer": "current_runtime_forecast",
                "timing_source": "forecast_history actual peak only",
                "days": "",
                "median_peak_timestamp_error_min": "",
                "p90_abs_peak_timestamp_error_min": "",
                "not_at_all_rate": "",
                "boundary_sensitivity_rate": "",
                "timing_verdict": "not_enough_predicted_peak_timestamps",
                "notes": "Runtime rows have actual/decision history but no clean forecast peak timestamp series in this benchmark.",
            },
            {
                "layer": "ecmwf_aifs_shadow",
                "timing_source": "daily max forecast only",
                "days": "",
                "median_peak_timestamp_error_min": "",
                "p90_abs_peak_timestamp_error_min": "",
                "not_at_all_rate": "",
                "boundary_sensitivity_rate": "",
                "timing_verdict": "not_a_timing_reference",
                "notes": "AIFS shadow rows compare max values, not LLBG airport peak timestamp.",
            },
        ]
    )
    return rows


def _boundary_rate(repo_root: Path) -> Optional[float]:
    rows = [row for row in _read_csv_rows(repo_root / MAX_TIMELINE_PATH) if _clean(row.get("timeline_status")) == "ok"]
    if not rows:
        return None
    return sum(_clean(row.get("boundary_sensitivity")) == "True" for row in rows) / len(rows)


def _markdown_table(rows: Sequence[Dict[str, Any]], columns: Sequence[str]) -> List[str]:
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_clean(row.get(column)) for column in columns) + " |")
    if not rows:
        lines.append("| " + " | ".join("-" for _ in columns) + " |")
    return lines


def _top_score_rows(score_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    wanted = {
        "archive_raw_truth",
        "max_preserving_bucket",
        "hybrid_bucket",
        "last_valid_bucket",
        "current_runtime_forecast",
        "aifs_single",
        "aifs_ens_mean",
        "consensus_runtime_models",
        "consensus_internal_aifs",
        "consensus_all_available",
    }
    return [row for row in score_rows if row.get("layer") in wanted]


def render_benchmark_report(panel_rows: Sequence[Dict[str, Any]], score_rows: Sequence[Dict[str, Any]], timing_rows: Sequence[Dict[str, Any]]) -> str:
    archive_rows = [row for row in panel_rows if row.get("section") == "archive_reconstruction"]
    operational_rows = [row for row in panel_rows if str(row.get("section", "")).startswith("operational")]
    direct_model_archive_overlap = sum(
        1
        for row in panel_rows
        if row.get("direct_archive_overlap") is True
        and any(_safe_float(row.get(key)) is not None for key in ["current_runtime_forecast_c", "aifs_single_dailymax_c", "consensus_all_available_c"])
    )
    lines = [
        "# LLBG Consensus Benchmark",
        "",
        "Scope: shadow-only comparison. Live truth, settlement logic, production thresholds, and alert routing are unchanged.",
        "",
        "## Data Windows",
        "",
        f"- Archive actuals: `{ARCHIVE_START}` to `{ARCHIVE_END}`, rows `{len(archive_rows)}`.",
        f"- Operational/runtime/shadow forecast rows available in this repo: `{len(operational_rows)}`.",
        f"- Direct date-matched model-vs-archive overlap: `{direct_model_archive_overlap}` days.",
        "- Because runtime/ECMWF rows are mainly 2026, consensus uplift is an operational shadow sample, not a proven 2023-2025 archive calibration.",
        "",
        "## Layer Scorecard",
        "",
    ]
    lines.extend(
        _markdown_table(
            _top_score_rows(score_rows),
            [
                "layer",
                "n_days",
                "mae_c",
                "bias_c",
                "rmse_c",
                "daily_max_hit_rate",
                "calibration_slope",
                "consensus_gain_over_best_single_mae_c",
                "verdict",
            ],
        )
    )
    lines.extend(["", "## Peak Timing Impact", ""])
    lines.extend(
        _markdown_table(
            timing_rows,
            [
                "layer",
                "days",
                "median_peak_timestamp_error_min",
                "p90_abs_peak_timestamp_error_min",
                "not_at_all_rate",
                "timing_verdict",
            ],
        )
    )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- The archive improves actuals quality and timing reconstruction, especially by preserving intra-hour peaks.",
            "- `max_preserving` and `hybrid` are safe archive policies for daily max; `last_valid` remains unsafe for hard max or alert timing.",
            "- The current runtime sample is useful but too small and not archive-overlapping; it should not retune production thresholds by itself.",
            "- ECMWF AIFS and consensus are support diagnostics only until a larger date-matched forecast archive proves uplift over the best single layer.",
            "",
        ]
    )
    return "\n".join(lines)


def _find_score(score_rows: Sequence[Dict[str, Any]], layer: str) -> Dict[str, Any]:
    return next((row for row in score_rows if row.get("layer") == layer), {})


def render_recommendation(score_rows: Sequence[Dict[str, Any]], timing_rows: Sequence[Dict[str, Any]]) -> str:
    current_runtime = _find_score(score_rows, "current_runtime_forecast")
    consensus_all = _find_score(score_rows, "consensus_all_available")
    last_valid = _find_score(score_rows, "last_valid_bucket")
    hybrid = _find_score(score_rows, "hybrid_bucket")
    lines = [
        "# LLBG Consensus Recommendation",
        "",
        "## Verdict",
        "",
        "- LLBG archive should become the primary historical actuals and timing reference for backtest/nightly quality work.",
        "- LLBG archive should not replace live direct-observation truth or settlement truth.",
        "- Consensus should remain shadow-only: current overlap is small and does not prove stable uplift over the best single source.",
        "",
        "## Best Layer By Use Case",
        "",
        "- Max detection: `raw_archive_observation`, `max_preserving_bucket`, or `hybrid_bucket`.",
        "- Timing: `raw_archive_observation`; `max_preserving`/`hybrid` preserve peak timing well enough for archive replay.",
        "- Runtime trend: `current_runtime_forecast` is the strongest operational sample available here, but it is 2026-only and needs more closeouts.",
        "- ECMWF AIFS: keep as shadow diagnostic until more LLBG rows accumulate.",
        "- Last-valid hourly replay: fallback-only for runtime-like state snapshots, not hard max/alert truth.",
        "",
        "## Key Numbers",
        "",
        f"- Hybrid archive MAE vs raw archive: `{hybrid.get('mae_c', '')}` over `{hybrid.get('n_days', '')}` days.",
        f"- Last-valid archive MAE vs raw archive: `{last_valid.get('mae_c', '')}`; verdict `{last_valid.get('verdict', '')}`.",
        f"- Current runtime forecast MAE: `{current_runtime.get('mae_c', '')}` over `{current_runtime.get('n_days', '')}` operational rows.",
        f"- Consensus-all MAE: `{consensus_all.get('mae_c', '')}`; gain vs best single: `{consensus_all.get('consensus_gain_over_best_single_mae_c', '')}`.",
        "",
        "## Operational Guardrails",
        "",
        "- Do not cherry-pick archive days; use the full archive window for historical actuals.",
        "- Keep raw and bucketed archive views separate.",
        "- Do not use consensus to override direct observation or settlement-aware max.",
        "- Promote consensus only after repeated date-matched walk-forward runs show positive gain over the best single layer.",
        "",
    ]
    return "\n".join(lines)


def build_llbg_consensus_benchmark_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    panel_rows = build_benchmark_panel_rows(root)
    score_rows = build_layer_scorecard_rows(panel_rows)
    timing_rows = build_peak_timing_compare_rows(root)

    panel_path = root / BENCHMARK_PANEL_PATH
    score_path = root / LAYER_SCORECARD_PATH
    timing_path = root / PEAK_TIMING_COMPARE_PATH
    report_path = root / BENCHMARK_REPORT_PATH
    recommendation_path = root / CONSENSUS_RECOMMENDATION_PATH

    _write_csv_rows(panel_path, panel_rows)
    _write_csv_rows(score_path, score_rows)
    _write_csv_rows(timing_path, timing_rows)
    _write_text(report_path, render_benchmark_report(panel_rows, score_rows, timing_rows))
    _write_text(recommendation_path, render_recommendation(score_rows, timing_rows))

    return {
        "panel_path": str(panel_path),
        "scorecard_path": str(score_path),
        "timing_path": str(timing_path),
        "report_path": str(report_path),
        "recommendation_path": str(recommendation_path),
        "panel_rows": len(panel_rows),
        "score_rows": len(score_rows),
        "timing_rows": len(timing_rows),
    }


__all__ = [
    "build_benchmark_panel_rows",
    "build_layer_scorecard_rows",
    "build_llbg_consensus_benchmark_outputs",
    "build_peak_timing_compare_rows",
    "render_benchmark_report",
    "render_recommendation",
]
