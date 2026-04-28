from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]

FORECAST_HISTORY_PATH = Path("forecast_history.json")
MOSCOW_DAILY_MAX_PATH = Path("reports/analysis/moscow_daily_max_series.csv")
MOSCOW_READINESS_PATH = Path("reports/analysis/moscow_archive_readiness.md")
CITY_QUALITY_PATH = Path("reports/analysis/polymeteo_city_quality_summary.csv")
BACKTEST_METRICS_PATH = Path("reports/analysis/polymeteo_backtest_aggregate_metrics.csv")
PEAK_TIMING_TRACE_PATH = Path("reports/analysis/peak_timing_trace_uuww.csv")
POLYTRADE_SIGNALS_PATH = Path("runtime/polytrade_signals.json")
SETTLEMENT_ALIGNMENT_PATH = Path("runtime/settlement_alignment.json")
TEMPERATURE_SAFETY_PATH = Path("runtime/temperature_safety_dashboard.json")

SHADOW_CALIBRATION_PATH = Path("reports/analysis/moscow_shadow_calibration.csv")
SHADOW_SUMMARY_PATH = Path("reports/analysis/moscow_shadow_calibration_summary.md")
TIMING_SUMMARY_PATH = Path("reports/analysis/moscow_timing_lite_summary.md")
SEASONAL_SUMMARY_PATH = Path("reports/analysis/moscow_seasonal_calibration.md")
ROLE_DECISION_PATH = Path("reports/analysis/moscow_role_decision_lite.md")


def _read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _fmt(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return ""
    return f"{value:.{digits}f}"


def _mean(values: Sequence[float]) -> Optional[float]:
    return statistics.fmean(values) if values else None


def _median(values: Sequence[float]) -> Optional[float]:
    return statistics.median(values) if values else None


def _rmse(errors: Sequence[float]) -> Optional[float]:
    if not errors:
        return None
    return math.sqrt(statistics.fmean(error * error for error in errors))


def _season(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (6, 7, 8):
        return "summer"
    return "transition"


def _load_forecast_rows(root: Path) -> List[Dict[str, Any]]:
    path = root / FORECAST_HISTORY_PATH
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_rows = data.get("UUWW", [])
    if isinstance(raw_rows, dict):
        rows = []
        for local_date, payload in raw_rows.items():
            item = dict(payload or {})
            item.setdefault("date", local_date)
            rows.append(item)
        return rows
    if isinstance(raw_rows, list):
        return [dict(row or {}) for row in raw_rows]
    return []


def _load_archive_daily(root: Path) -> Dict[str, Dict[str, str]]:
    rows = _read_csv(root / MOSCOW_DAILY_MAX_PATH)
    return {str(row.get("local_date")): row for row in rows if row.get("local_date")}


def _direction_bucket(error: float) -> str:
    if abs(error) <= 1.0:
        if abs(error) <= 0.1:
            return "normal_exact"
        return "normal_within_1c"
    if error < -1.0:
        return "overforecast_gt_1c"
    return "underforecast_gt_1c"


def _build_shadow_calibration(root: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    forecast_rows = _load_forecast_rows(root)
    archive_by_day = _load_archive_daily(root)
    output: List[Dict[str, Any]] = []
    for row in sorted(forecast_rows, key=lambda item: str(item.get("date", ""))):
        local_date = str(row.get("date", "")).strip()
        actual = _safe_float(row.get("real_max"))
        predicted = _safe_float(row.get("predicted_max"))
        if not local_date or actual is None or predicted is None:
            continue
        month = int(str(local_date)[5:7])
        error = actual - predicted
        model_maxes = row.get("model_maxes") if isinstance(row.get("model_maxes"), dict) else {}
        ecmwf = _safe_float(model_maxes.get("ecmwf_ifs025"))
        model_range = row.get("model_range") if isinstance(row.get("model_range"), list) else []
        range_values = [_safe_float(value) for value in model_range]
        range_values = [value for value in range_values if value is not None]
        archive_row = archive_by_day.get(local_date) or {}
        archive_actual = _safe_float(archive_row.get("daily_max_c"))
        output.append(
            {
                "date": local_date,
                "season": _season(month),
                "actual_max_c": _fmt(actual, 1),
                "predicted_max_c": _fmt(predicted, 1),
                "error_actual_minus_pred_c": _fmt(error, 2),
                "abs_error_c": _fmt(abs(error), 2),
                "hit_within_1c": "yes" if abs(error) <= 1.0 else "no",
                "direction_bucket": _direction_bucket(error),
                "signed_direction": "runtime_overforecast" if error < -0.1 else ("runtime_underforecast" if error > 0.1 else "near_exact"),
                "ecmwf_ifs025_max_c": _fmt(ecmwf, 1),
                "ecmwf_error_actual_minus_pred_c": _fmt(actual - ecmwf, 2) if ecmwf is not None else "",
                "model_range_min_c": _fmt(min(range_values), 1) if range_values else "",
                "model_range_max_c": _fmt(max(range_values), 1) if range_values else "",
                "model_spread_c": _fmt(max(range_values) - min(range_values), 2) if len(range_values) >= 2 else "",
                "archive_daily_max_c": _fmt(archive_actual, 1),
                "archive_overlap_available": "yes" if archive_actual is not None else "no",
                "source": "forecast_history_current_runtime_closeout_sample",
                "notes": "No overlap with Moscow NOAA archive window." if archive_actual is None else "Archive overlap available.",
            }
        )
    errors = [_safe_float(row["error_actual_minus_pred_c"]) for row in output]
    errors = [value for value in errors if value is not None]
    abs_errors = [abs(value) for value in errors]
    ecmwf_errors = [_safe_float(row["ecmwf_error_actual_minus_pred_c"]) for row in output]
    ecmwf_errors = [value for value in ecmwf_errors if value is not None]
    summary = {
        "n": len(output),
        "mae": _mean(abs_errors),
        "bias_actual_minus_pred": _mean(errors),
        "rmse": _rmse(errors),
        "median_absolute_error": _median(abs_errors),
        "hit_rate_within_1c": sum(1 for error in errors if abs(error) <= 1.0) / len(errors) if errors else None,
        "direction_overforecast_share": sum(1 for error in errors if error < -0.1) / len(errors) if errors else None,
        "direction_underforecast_share": sum(1 for error in errors if error > 0.1) / len(errors) if errors else None,
        "near_exact_share": sum(1 for error in errors if abs(error) <= 0.1) / len(errors) if errors else None,
        "archive_overlap_days": sum(1 for row in output if row["archive_overlap_available"] == "yes"),
        "ecmwf_n": len(ecmwf_errors),
        "ecmwf_mae": _mean([abs(value) for value in ecmwf_errors]),
        "ecmwf_bias_actual_minus_pred": _mean(ecmwf_errors),
    }
    return output, summary


def _parse_hour(value: str) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if "T" in text:
            return datetime.fromisoformat(text).hour
        return int(text.split(":", 1)[0])
    except (ValueError, IndexError):
        return None


def _timing_stats(rows: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    ok_rows = [row for row in rows if row.get("daily_max_time_local") and row.get("quality_flag") == "ok"]
    hours = [_parse_hour(str(row.get("daily_max_time_local"))) for row in ok_rows]
    hours = [hour for hour in hours if hour is not None]
    counter = Counter(hours)
    n = len(hours)
    return {
        "n": n,
        "median_peak_hour": _median([float(hour) for hour in hours]),
        "core_13_16_rate": sum(1 for hour in hours if 13 <= hour <= 16) / n if n else None,
        "early_0_8_rate": sum(1 for hour in hours if 0 <= hour <= 8) / n if n else None,
        "late_17_23_rate": sum(1 for hour in hours if 17 <= hour <= 23) / n if n else None,
        "common_hours": counter.most_common(6),
    }


def _timing_stats_by_season(rows: Sequence[Dict[str, str]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in rows:
        local_date = str(row.get("local_date", ""))
        if len(local_date) < 7:
            continue
        grouped[_season(int(local_date[5:7]))].append(row)
    return {season: _timing_stats(group_rows) for season, group_rows in sorted(grouped.items())}


def _load_peak_trace_stats(root: Path) -> Dict[str, Any]:
    rows = _read_csv(root / PEAK_TIMING_TRACE_PATH)
    if not rows:
        return {"rows": 0}
    dynamic_hours = [_safe_float(row.get("dynamic_peak_local_h")) for row in rows]
    dynamic_hours = [value for value in dynamic_hours if value is not None]
    timing_errors = [_safe_float(row.get("live_row_peak_timing_error_h")) for row in rows]
    timing_errors = [value for value in timing_errors if value is not None]
    actual_times = [row.get("live_row_actual_peak_local") for row in rows if row.get("live_row_actual_peak_local")]
    issued_times = [row.get("live_row_issued_peak_local") for row in rows if row.get("live_row_issued_peak_local")]
    return {
        "rows": len(rows),
        "dynamic_peak_median_h": _median(dynamic_hours),
        "dynamic_peak_min_h": min(dynamic_hours) if dynamic_hours else None,
        "dynamic_peak_max_h": max(dynamic_hours) if dynamic_hours else None,
        "median_abs_timing_error_h": _median([abs(value) for value in timing_errors]),
        "p90_abs_timing_error_h": sorted([abs(value) for value in timing_errors])[int(0.9 * (len(timing_errors) - 1))] if timing_errors else None,
        "latest_issued_peak_local": issued_times[-1] if issued_times else "",
        "latest_actual_peak_local": actual_times[-1] if actual_times else "",
    }


def _seasonal_calibration(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[float]] = defaultdict(list)
    for row in rows:
        error = _safe_float(row.get("error_actual_minus_pred_c"))
        if error is not None:
            grouped[str(row.get("season"))].append(error)
    result: Dict[str, Dict[str, Any]] = {}
    for season in ("winter", "transition", "summer"):
        errors = grouped.get(season, [])
        result[season] = {
            "n": len(errors),
            "mae": _mean([abs(error) for error in errors]),
            "bias_actual_minus_pred": _mean(errors),
            "hit_rate_within_1c": sum(1 for error in errors if abs(error) <= 1.0) / len(errors) if errors else None,
            "overforecast_share": sum(1 for error in errors if error < -0.1) / len(errors) if errors else None,
        }
    return result


def _extract_readiness_status(root: Path) -> str:
    path = root / MOSCOW_READINESS_PATH
    if not path.exists():
        return "unknown"
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("- Status:"):
            return line.split("`")[1] if "`" in line else line.split(":", 1)[-1].strip()
    return "unknown"


def _city_quality_row(root: Path) -> Dict[str, str]:
    for row in _read_csv(root / CITY_QUALITY_PATH):
        if row.get("icao") == "UUWW":
            return row
    return {}


def _backtest_station_row(root: Path) -> Dict[str, str]:
    for row in _read_csv(root / BACKTEST_METRICS_PATH):
        if row.get("scope") == "station_day_final" and row.get("segment") == "station" and row.get("segment_value") == "UUWW":
            return row
    return {}


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _find_uuww_payload(obj: Any) -> Dict[str, Any]:
    if isinstance(obj, dict):
        if obj.get("icao") == "UUWW":
            return obj
        if isinstance(obj.get("UUWW"), dict):
            return obj["UUWW"]
        for value in obj.values():
            found = _find_uuww_payload(value)
            if found:
                return found
    if isinstance(obj, list):
        for value in obj:
            found = _find_uuww_payload(value)
            if found:
                return found
    return {}


def _current_runtime_context(root: Path) -> Dict[str, Any]:
    signals = _find_uuww_payload(_load_json(root / POLYTRADE_SIGNALS_PATH))
    settlement = _find_uuww_payload(_load_json(root / SETTLEMENT_ALIGNMENT_PATH))
    safety = _find_uuww_payload(_load_json(root / TEMPERATURE_SAFETY_PATH))
    return {
        "day_max": signals.get("day_max"),
        "predicted_max": signals.get("predicted_max"),
        "model_max_avg": signals.get("model_max_avg"),
        "model_spread_c": signals.get("model_spread_c"),
        "model_agreement": signals.get("model_agreement"),
        "range_state": signals.get("range_state"),
        "range_hint": signals.get("range_hint"),
        "decision": signals.get("decision"),
        "decision_reason": signals.get("decision_reason"),
        "confidence": signals.get("confidence") or settlement.get("confidence") or safety.get("confidence"),
        "truth_status": settlement.get("truth_status") or safety.get("truth_status"),
        "source_divergence_status": settlement.get("source_divergence_status") or safety.get("source_divergence_status"),
        "alert_status": settlement.get("alert_status") or safety.get("alert_status"),
        "preview_status": signals.get("preview_status"),
        "preview_reason": signals.get("preview_reason"),
    }


def _role_decision(
    readiness: str,
    summary: Dict[str, Any],
    timing: Dict[str, Any],
    trace: Dict[str, Any],
    quality: Dict[str, str],
) -> Tuple[str, List[str], List[str], List[str]]:
    blockers: List[str] = []
    allowed: List[str] = []
    forbidden: List[str] = []

    if readiness != "READY":
        blockers.append(f"archive readiness is {readiness}, not READY")
    if int(summary.get("n") or 0) < 20:
        blockers.append("runtime closeout sample is still small")
    if (summary.get("bias_actual_minus_pred") or 0.0) < -0.25:
        blockers.append("current runtime sample has a mild warm bias")
    if (timing.get("core_13_16_rate") or 0.0) < 0.45:
        blockers.append("archive peak timing is mixed; not a clean solar-peak city every day")
    if (trace.get("median_abs_timing_error_h") or 0.0) >= 2.0:
        blockers.append("recent peak-timing trace shows a large boundary/late-peak risk")
    if quality.get("promotability_status") == "needs_gating":
        blockers.append("network quality layer still says needs_gating")

    allowed.extend(
        [
            "daily network summary and operator narrative",
            "Telegram card reasoning as support-only context",
            "nightly archive/timing sanity checks inside available NOAA window",
            "shadow comparisons for Moscow-specific cold/transition regimes",
        ]
    )
    forbidden.extend(
        [
            "market-confirmed max authority",
            "aggressive alert or threshold retuning",
            "floor override or auto-trade logic",
            "promotion to LLBG-style trusted backbone before post-cutoff source continuity is repaired",
        ]
    )

    if len(blockers) >= 3:
        return "LIMITED-SUPPORT", blockers, allowed, forbidden
    if len(blockers) >= 1:
        return "SHADOW-CITY", blockers, allowed[:2], forbidden
    return "SUPPORT-CITY", blockers, allowed, forbidden


def _pct(value: Optional[float]) -> str:
    return "" if value is None else f"{value * 100:.1f}%"


def _write_shadow_summary(
    path: Path,
    rows: Sequence[Dict[str, Any]],
    summary: Dict[str, Any],
    backtest_row: Dict[str, str],
    current: Dict[str, Any],
) -> None:
    lines = [
        "# Moscow Shadow Calibration Lite",
        "",
        "- Scope: `UUWW` Moscow, shadow-only; live truth, alerts, thresholds, and trading logic are untouched.",
        "- Primary matched runtime sample: `forecast_history.json` closeout rows.",
        "- Important limitation: the 2026 runtime sample does not overlap the NOAA archive window ending `2025-08-24`.",
        "",
        "## Runtime vs realized closeout",
        "",
        f"- Matched days: `{summary.get('n', 0)}`.",
        f"- MAE: `{_fmt(summary.get('mae'), 3)}C`.",
        f"- Bias actual-minus-predicted: `{_fmt(summary.get('bias_actual_minus_pred'), 3)}C` (negative means runtime ran warm).",
        f"- RMSE: `{_fmt(summary.get('rmse'), 3)}C`.",
        f"- Median absolute error: `{_fmt(summary.get('median_absolute_error'), 3)}C`.",
        f"- Hit-rate within +/-1C: `{_pct(summary.get('hit_rate_within_1c'))}`.",
        f"- Directional overforecast share: `{_pct(summary.get('direction_overforecast_share'))}`.",
        f"- Near-exact share: `{_pct(summary.get('near_exact_share'))}`.",
        "",
        "## ECMWF sub-sample",
        "",
        f"- ECMWF rows available in `model_maxes`: `{summary.get('ecmwf_n', 0)}`.",
        f"- ECMWF MAE on available rows: `{_fmt(summary.get('ecmwf_mae'), 3)}C`.",
        f"- ECMWF bias actual-minus-predicted: `{_fmt(summary.get('ecmwf_bias_actual_minus_pred'), 3)}C`.",
        "",
        "## Nightly backtest context",
        "",
    ]
    if backtest_row:
        lines.extend(
            [
                f"- Station-day final n: `{backtest_row.get('n')}`.",
                f"- Station-day final MAE: `{backtest_row.get('mae')}`.",
                f"- Station-day final bias: `{backtest_row.get('bias')}`.",
                f"- Station-day final contract hit-rate: `{backtest_row.get('contract_hit_rate')}`.",
            ]
        )
    else:
        lines.append("- No station-day final aggregate row found for `UUWW`.")
    lines.extend(
        [
            "",
            "## Current runtime context",
            "",
            f"- Current day max / predicted max: `{current.get('day_max')}` / `{current.get('predicted_max')}`.",
            f"- Truth status / divergence: `{current.get('truth_status')}` / `{current.get('source_divergence_status')}`.",
            f"- Alert status: `{current.get('alert_status')}`.",
            f"- Trading decision: `{current.get('decision')}` ({current.get('decision_reason')}).",
            f"- Preview status: `{current.get('preview_status')}`.",
            f"- Model agreement / spread: `{current.get('model_agreement')}` / `{current.get('model_spread_c')}`.",
            f"- Range hint: `{current.get('range_hint')}`.",
            "",
            "## Interpretation",
            "",
            "- Error size is small in the current matched sample, but the sample is short and April-heavy.",
            "- The model is directionally a little warm, so confidence should not be inflated from this evidence alone.",
            "- This supports Moscow as a cautious support city, not as an independent market-truth authority.",
        ]
    )
    _write_text(path, "\n".join(lines) + "\n")


def _write_timing_summary(path: Path, archive_timing: Dict[str, Any], by_season: Dict[str, Dict[str, Any]], trace: Dict[str, Any]) -> None:
    common = ", ".join(f"{hour}:00 ({count})" for hour, count in archive_timing.get("common_hours", []))
    lines = [
        "# Moscow Timing Lite Summary",
        "",
        "- Scope: lightweight timing check from `moscow_daily_max_series.csv` plus existing `peak_timing_trace_uuww.csv`.",
        "- This is not a full LLBG-style lag audit.",
        "",
        "## Archive peak timing",
        "",
        f"- Good daily max days: `{archive_timing.get('n', 0)}`.",
        f"- Median observed peak hour: `{_fmt(archive_timing.get('median_peak_hour'), 1)} LT`.",
        f"- Peak inside 13-16 LT: `{_pct(archive_timing.get('core_13_16_rate'))}`.",
        f"- Peak during 00-08 LT: `{_pct(archive_timing.get('early_0_8_rate'))}`.",
        f"- Peak during 17-23 LT: `{_pct(archive_timing.get('late_17_23_rate'))}`.",
        f"- Common peak hours: {common or '`none`'}.",
        "",
        "## Runtime timing trace",
        "",
        f"- Trace rows: `{trace.get('rows', 0)}`.",
        f"- Runtime expected dynamic peak median: `{_fmt(trace.get('dynamic_peak_median_h'), 2)} LT`.",
        f"- Median absolute timing error in trace: `{_fmt(trace.get('median_abs_timing_error_h'), 2)}h`.",
        f"- P90 absolute timing error in trace: `{_fmt(trace.get('p90_abs_timing_error_h'), 2)}h`.",
        f"- Latest issued/actual peak local: `{trace.get('latest_issued_peak_local', '')}` / `{trace.get('latest_actual_peak_local', '')}`.",
        "",
        "## Verdict",
        "",
    ]
    core_rate = archive_timing.get("core_13_16_rate") or 0.0
    trace_error = trace.get("median_abs_timing_error_h") or 0.0
    if core_rate >= 0.55 and trace_error < 2.0:
        verdict = "Moscow timing looks mostly normal: archive peaks cluster in the expected afternoon window and runtime timing is not showing a large recent lag."
    elif core_rate >= 0.40:
        verdict = "Moscow timing is usable but mixed: many days peak in the normal afternoon window, while boundary and late-closeout regimes remain visible."
    else:
        verdict = "Moscow timing is mixed/fragile: archive peaks do not consistently sit in the 13-16 LT window, so timing should stay support-only."
    lines.append(f"- {verdict}")
    lines.append("")
    lines.append("## Seasonal timing split")
    lines.append("")
    lines.append("| Season | Good days | Median peak LT | 13-16 LT rate | 00-08 LT rate | 17-23 LT rate |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for season in ("winter", "transition", "summer"):
        stats = by_season.get(season, {})
        lines.append(
            f"| {season} | {stats.get('n', 0)} | {_fmt(stats.get('median_peak_hour'), 1)} | "
            f"{_pct(stats.get('core_13_16_rate'))} | {_pct(stats.get('early_0_8_rate'))} | {_pct(stats.get('late_17_23_rate'))} |"
        )
    _write_text(path, "\n".join(lines) + "\n")


def _write_seasonal_summary(path: Path, seasonal_runtime: Dict[str, Dict[str, Any]], seasonal_timing: Dict[str, Dict[str, Any]]) -> None:
    lines = [
        "# Moscow Seasonal Calibration Lite",
        "",
        "- Runtime matched sample is currently April-heavy, so only the transition season has direct runtime-error evidence.",
        "- Archive timing is broader and covers the available 2023-2025 NOAA window.",
        "",
        "## Runtime error by season",
        "",
        "| Season | n | MAE | Bias actual-pred | +/-1C hit-rate | Overforecast share |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for season in ("winter", "transition", "summer"):
        stats = seasonal_runtime.get(season, {})
        lines.append(
            f"| {season} | {stats.get('n', 0)} | {_fmt(stats.get('mae'), 3)} | "
            f"{_fmt(stats.get('bias_actual_minus_pred'), 3)} | {_pct(stats.get('hit_rate_within_1c'))} | "
            f"{_pct(stats.get('overforecast_share'))} |"
        )
    lines.extend(
        [
            "",
            "## Archive timing by season",
            "",
            "| Season | Good days | Median peak LT | 13-16 LT rate | Comment |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
    )
    for season in ("winter", "transition", "summer"):
        stats = seasonal_timing.get(season, {})
        core = stats.get("core_13_16_rate") or 0.0
        if stats.get("n", 0) == 0:
            comment = "no data"
        elif core >= 0.55:
            comment = "mostly normal solar peak"
        elif core >= 0.35:
            comment = "mixed but usable"
        else:
            comment = "boundary/advection timing risk"
        lines.append(
            f"| {season} | {stats.get('n', 0)} | {_fmt(stats.get('median_peak_hour'), 1)} | {_pct(stats.get('core_13_16_rate'))} | {comment} |"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- There is not enough winter/summer runtime-error evidence yet to tune Moscow by season.",
            "- Archive timing says Moscow is not always a clean afternoon-peak city; cold-season and boundary regimes need caution.",
            "- Seasonal calibration should stay shadow-only until more closeout-matched runtime samples accumulate.",
        ]
    )
    _write_text(path, "\n".join(lines) + "\n")


def _write_role_decision(
    path: Path,
    role: str,
    blockers: Sequence[str],
    allowed: Sequence[str],
    forbidden: Sequence[str],
    readiness: str,
    summary: Dict[str, Any],
    timing: Dict[str, Any],
    quality: Dict[str, str],
    current: Dict[str, Any],
) -> None:
    lines = [
        "# Moscow Role Decision Lite",
        "",
        f"- Recommended role: `{role}`.",
        f"- Archive readiness: `{readiness}`.",
        f"- Runtime sample: `{summary.get('n', 0)}` matched closeout days.",
        f"- Runtime MAE: `{_fmt(summary.get('mae'), 3)}C`; bias actual-minus-predicted: `{_fmt(summary.get('bias_actual_minus_pred'), 3)}C`.",
        f"- Archive 13-16 LT peak rate: `{_pct(timing.get('core_13_16_rate'))}`.",
        f"- Existing network promotability status: `{quality.get('promotability_status', 'unknown')}`.",
        f"- Current truth/divergence: `{current.get('truth_status')}` / `{current.get('source_divergence_status')}`.",
        f"- Current preview status: `{current.get('preview_status')}`.",
        "",
        "## Why this role",
        "",
    ]
    if blockers:
        lines.extend(f"- {blocker}." for blocker in blockers)
    else:
        lines.append("- No major blocker found in the lite evidence set.")
    lines.extend(["", "## Allowed Uses", ""])
    lines.extend(f"- {item}." for item in allowed)
    lines.extend(["", "## Not Allowed", ""])
    lines.extend(f"- {item}." for item in forbidden)
    lines.extend(
        [
            "",
            "## Moscow In Network Context",
            "",
            "- Moscow is stronger than a pure weak/shadow city because live control already treats `UUWW` as part of the green subset and current runtime closeout errors are small.",
            "- It is still not LLBG-like: the historical archive has a post-2025 cutoff, forecast evidence is short, and timing can fall into boundary/late regimes.",
            "- Best next step is a guarded Moscow timing/bucket audit inside the available NOAA window, while keeping market-confirmed logic unchanged.",
            "- If post-cutoff source continuity is repaired and another 2-4 weeks of closeout evidence stays stable, Moscow can be reconsidered for broader support use.",
        ]
    )
    _write_text(path, "\n".join(lines) + "\n")


def build(root: Path) -> Dict[str, Any]:
    calibration_rows, summary = _build_shadow_calibration(root)
    _write_csv(
        root / SHADOW_CALIBRATION_PATH,
        calibration_rows,
        [
            "date",
            "season",
            "actual_max_c",
            "predicted_max_c",
            "error_actual_minus_pred_c",
            "abs_error_c",
            "hit_within_1c",
            "direction_bucket",
            "signed_direction",
            "ecmwf_ifs025_max_c",
            "ecmwf_error_actual_minus_pred_c",
            "model_range_min_c",
            "model_range_max_c",
            "model_spread_c",
            "archive_daily_max_c",
            "archive_overlap_available",
            "source",
            "notes",
        ],
    )

    daily_rows = _read_csv(root / MOSCOW_DAILY_MAX_PATH)
    timing = _timing_stats(daily_rows)
    seasonal_timing = _timing_stats_by_season(daily_rows)
    trace = _load_peak_trace_stats(root)
    seasonal_runtime = _seasonal_calibration(calibration_rows)
    readiness = _extract_readiness_status(root)
    quality = _city_quality_row(root)
    backtest_row = _backtest_station_row(root)
    current = _current_runtime_context(root)
    role, blockers, allowed, forbidden = _role_decision(readiness, summary, timing, trace, quality)

    _write_shadow_summary(root / SHADOW_SUMMARY_PATH, calibration_rows, summary, backtest_row, current)
    _write_timing_summary(root / TIMING_SUMMARY_PATH, timing, seasonal_timing, trace)
    _write_seasonal_summary(root / SEASONAL_SUMMARY_PATH, seasonal_runtime, seasonal_timing)
    _write_role_decision(root / ROLE_DECISION_PATH, role, blockers, allowed, forbidden, readiness, summary, timing, quality, current)
    return {
        "role": role,
        "matched_days": summary.get("n", 0),
        "mae": summary.get("mae"),
        "bias_actual_minus_pred": summary.get("bias_actual_minus_pred"),
        "hit_rate_within_1c": summary.get("hit_rate_within_1c"),
        "archive_peak_13_16_rate": timing.get("core_13_16_rate"),
        "readiness": readiness,
        "paths": [
            str(root / SHADOW_CALIBRATION_PATH),
            str(root / SHADOW_SUMMARY_PATH),
            str(root / TIMING_SUMMARY_PATH),
            str(root / SEASONAL_SUMMARY_PATH),
            str(root / ROLE_DECISION_PATH),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Moscow shadow calibration and role decision artifacts.")
    parser.add_argument("--root", default=str(REPO_ROOT), help="Repository root.")
    args = parser.parse_args()
    result = build(Path(args.root))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
