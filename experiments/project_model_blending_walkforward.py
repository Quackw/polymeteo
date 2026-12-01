from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only walk-forward evaluator for the Model Blending Lab.

The evaluator joins issue-time backtest snapshots with final source
verification rows. It checks whether the blend improves over model average and
runtime forecast. It does not change live forecasts, max truth, thresholds, or
alerts.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from experiments.project_model_blending_lab import build_weighted_model_blend
from project_paths import BASE_DIR


WALKFORWARD_ROWS_PATH = Path("reports/analysis/model_blending_walkforward.csv")
WALKFORWARD_SCORECARD_PATH = Path("reports/analysis/model_blending_walkforward_scorecard.csv")
WALKFORWARD_REPORT_PATH = Path("reports/analysis/model_blending_walkforward.md")
WALKFORWARD_RECOMMENDATION_PATH = Path("reports/analysis/model_blending_rollout_recommendation.md")


def load_backtest_snapshot_rows(backtest_dir: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not backtest_dir.exists():
        return rows
    for path in sorted(backtest_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    rows.sort(key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or ""), str(row.get("timestamp_utc") or "")))
    return rows


def load_actual_daymax_by_city_date(source_verification_path: Path) -> Dict[Tuple[str, str], Dict[str, Any]]:
    actuals: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if not source_verification_path.exists():
        return actuals
    for line in source_verification_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        icao = str(row.get("icao") or "")
        date = str(row.get("date_local") or "")
        actual = _safe_float(row.get("actual_daymax"))
        if not icao or not date or actual is None:
            continue
        key = (icao, date)
        previous = actuals.get(key)
        if previous is None or _parse_dt(row.get("issued_at_utc")) >= _parse_dt(previous.get("issued_at_utc")):
            actuals[key] = {
                "icao": icao,
                "date_local": date,
                "actual_daymax": actual,
                "issued_at_utc": row.get("issued_at_utc") or "",
                "verification_quality_grade": row.get("verification_quality_grade") or "",
                "settlement_truth_check": row.get("settlement_truth_check") or "",
                "source_conflict_flags": _pipe_flags(row.get("source_conflict_flags_at_issue") or row.get("conflict_flags_at_issue")),
            }
    return actuals


def select_first_model_snapshot_per_city_day(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    selected: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "")
        date = str(row.get("local_date") or "")
        model_maxes = ((row.get("models") or {}).get("maxes") or {})
        if not icao or not date or not isinstance(model_maxes, dict) or not model_maxes:
            continue
        key = (icao, date)
        previous = selected.get(key)
        if previous is None or str(row.get("timestamp_utc") or "") < str(previous.get("timestamp_utc") or ""):
            selected[key] = row
    return sorted(selected.values(), key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or "")))


def build_model_blending_walkforward_rows(
    snapshot_rows: Sequence[Dict[str, Any]],
    actuals: Dict[Tuple[str, str], Dict[str, Any]],
) -> List[Dict[str, Any]]:
    selected = select_first_model_snapshot_per_city_day(snapshot_rows)
    rows: List[Dict[str, Any]] = []
    for row in selected:
        icao = str(row.get("icao") or "")
        date = str(row.get("local_date") or "")
        actual_row = actuals.get((icao, date))
        if not actual_row:
            continue
        actual = _safe_float(actual_row.get("actual_daymax"))
        if actual is None:
            continue
        models = row.get("models") or {}
        model_maxes = models.get("maxes") or {}
        if not isinstance(model_maxes, dict) or not model_maxes:
            continue
        forecast = row.get("forecast") or {}
        blend = build_weighted_model_blend(
            model_maxes,
            city_key=icao,
            regime=str((row.get("signals") or {}).get("range_state") or ""),
        )
        blend_value = _safe_float(blend.get("blend_value_c"))
        runtime_model_avg = _safe_float(models.get("avg"))
        forecast_final = _safe_float(forecast.get("final_max"))
        blend_error = _error(blend_value, actual)
        avg_error = _error(runtime_model_avg, actual)
        forecast_error = _error(forecast_final, actual)
        rows.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "date_local": date,
                "issue_timestamp_utc": row.get("timestamp_utc") or "",
                "issue_local_time": row.get("local_time") or "",
                "issue_bucket": issue_bucket(row.get("local_time")),
                "actual_daymax_c": _fmt(actual),
                "blend_value_c": _fmt(blend_value),
                "runtime_model_avg_c": _fmt(runtime_model_avg),
                "runtime_forecast_final_c": _fmt(forecast_final),
                "blend_error_c": _fmt(blend_error),
                "model_avg_error_c": _fmt(avg_error),
                "runtime_forecast_error_c": _fmt(forecast_error),
                "blend_abs_error_c": _fmt_abs(blend_error),
                "model_avg_abs_error_c": _fmt_abs(avg_error),
                "runtime_forecast_abs_error_c": _fmt_abs(forecast_error),
                "blend_status": blend.get("blend_status") or "",
                "model_count": blend.get("model_count"),
                "model_spread_c": _fmt(blend.get("model_spread_c")),
                "uncertainty_c": _fmt(blend.get("uncertainty_c")),
                "models_used": blend.get("models_used") or "",
                "settlement_truth_check": actual_row.get("settlement_truth_check") or "",
                "verification_quality_grade": actual_row.get("verification_quality_grade") or "",
                "source_conflict_flags": actual_row.get("source_conflict_flags") or "",
            }
        )
    rows.sort(key=lambda item: (str(item.get("icao")), str(item.get("date_local"))))
    return rows


def summarize_walkforward(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[("all", "all")].append(row)
        groups[("city", str(row.get("icao") or ""))].append(row)
        groups[("issue_bucket", str(row.get("issue_bucket") or ""))].append(row)
        groups[("blend_status", str(row.get("blend_status") or ""))].append(row)

    score_rows: List[Dict[str, Any]] = []
    for (segment, value), group_rows in sorted(groups.items()):
        score_rows.append(_score_group(segment, value, group_rows))
    return score_rows


def rollout_recommendation(score_rows: Sequence[Dict[str, Any]], *, min_sample: int = 8) -> Dict[str, str]:
    overall = next((row for row in score_rows if row.get("segment") == "all"), {})
    sample = int(_safe_float(overall.get("sample_size")) or 0)
    gain_avg = _safe_float(overall.get("blend_gain_vs_model_avg_mae_c")) or 0.0
    gain_forecast = _safe_float(overall.get("blend_gain_vs_runtime_forecast_mae_c")) or 0.0
    blend_mae = _safe_float(overall.get("blend_mae_c"))
    if sample < min_sample:
        return {
            "verdict": "HOLD_SHADOW_LOW_SAMPLE",
            "reason": f"only {sample} matched city-days; need at least {min_sample}",
        }
    if gain_avg > 0.05 and gain_forecast >= -0.05:
        return {
            "verdict": "CARD_SUPPORT_CANDIDATE",
            "reason": f"blend improves model avg by {gain_avg:.2f}C MAE with blend MAE {blend_mae:.2f}C",
        }
    if gain_avg < -0.05 or gain_forecast < -0.10:
        return {
            "verdict": "HOLD_SHADOW_NEGATIVE_GAIN",
            "reason": f"blend does not beat baselines: gain_vs_avg={gain_avg:.2f}, gain_vs_forecast={gain_forecast:.2f}",
        }
    return {
        "verdict": "HOLD_SHADOW_FLAT_GAIN",
        "reason": "blend is roughly equal to baselines; keep collecting walk-forward evidence",
    }


def render_walkforward_report(rows: Sequence[Dict[str, Any]], score_rows: Sequence[Dict[str, Any]]) -> str:
    overall = next((row for row in score_rows if row.get("segment") == "all"), {})
    lines = [
        "# Model Blending Walk-Forward",
        "",
        "Status: shadow-only evaluation.",
        "",
        f"- Matched city-days: {overall.get('sample_size', 0)}",
        f"- Blend MAE: {overall.get('blend_mae_c', '')}C",
        f"- Runtime model avg MAE: {overall.get('model_avg_mae_c', '')}C",
        f"- Runtime forecast MAE: {overall.get('runtime_forecast_mae_c', '')}C",
        f"- Gain vs model avg: {overall.get('blend_gain_vs_model_avg_mae_c', '')}C",
        f"- Gain vs runtime forecast: {overall.get('blend_gain_vs_runtime_forecast_mae_c', '')}C",
        "",
        "Interpretation:",
        "",
        "- Positive gain means the blend reduced MAE against final daymax.",
        "- Negative gain means the blend was worse than the baseline.",
        "- This report uses first available model snapshot per city/day to avoid over-weighting repeated late snapshots.",
        "- No live forecast or alert behavior is changed.",
    ]
    return "\n".join(lines) + "\n"


def render_rollout_recommendation(recommendation: Dict[str, str]) -> str:
    return "\n".join(
        [
            "# Model Blending Rollout Recommendation",
            "",
            f"Verdict: **{recommendation.get('verdict')}**",
            "",
            f"Reason: {recommendation.get('reason')}",
            "",
            "Allowed next step:",
            "",
            "- If candidate: show as card/operator support only, never as settlement truth.",
            "- If hold: keep shadow and collect more date-matched rows.",
            "- Any live usage requires a separate rollout gate.",
        ]
    ) + "\n"


def build_model_blending_walkforward_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(repo_root) if repo_root is not None else BASE_DIR
    snapshots = load_backtest_snapshot_rows(root / "data" / "backtest_snapshots")
    actuals = load_actual_daymax_by_city_date(root / "data" / "source_verification.jsonl")
    rows = build_model_blending_walkforward_rows(snapshots, actuals)
    score_rows = summarize_walkforward(rows)
    recommendation = rollout_recommendation(score_rows)

    outputs = {
        "rows": root / WALKFORWARD_ROWS_PATH,
        "scorecard": root / WALKFORWARD_SCORECARD_PATH,
        "report": root / WALKFORWARD_REPORT_PATH,
        "recommendation": root / WALKFORWARD_RECOMMENDATION_PATH,
    }
    _write_csv(outputs["rows"], rows)
    _write_csv(outputs["scorecard"], score_rows)
    _write_text(outputs["report"], render_walkforward_report(rows, score_rows))
    _write_text(outputs["recommendation"], render_rollout_recommendation(recommendation))
    return outputs


def issue_bucket(local_time: Any) -> str:
    minutes = _minutes(local_time)
    if minutes is None:
        return "unknown"
    if minutes < 9 * 60:
        return "morning"
    if minutes < 13 * 60:
        return "pre_peak"
    if minutes < 17 * 60:
        return "peak_window"
    return "late_or_closeout"


def _score_group(segment: str, value: str, rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    blend_errors = [_safe_float(row.get("blend_error_c")) for row in rows]
    avg_errors = [_safe_float(row.get("model_avg_error_c")) for row in rows]
    forecast_errors = [_safe_float(row.get("runtime_forecast_error_c")) for row in rows]
    blend_errors = [error for error in blend_errors if error is not None]
    avg_errors = [error for error in avg_errors if error is not None]
    forecast_errors = [error for error in forecast_errors if error is not None]

    blend_mae = _mae(blend_errors)
    avg_mae = _mae(avg_errors)
    forecast_mae = _mae(forecast_errors)
    return {
        "segment": segment,
        "segment_value": value,
        "sample_size": len(rows),
        "blend_mae_c": _fmt(blend_mae),
        "model_avg_mae_c": _fmt(avg_mae),
        "runtime_forecast_mae_c": _fmt(forecast_mae),
        "blend_bias_c": _fmt(_mean(blend_errors)),
        "model_avg_bias_c": _fmt(_mean(avg_errors)),
        "runtime_forecast_bias_c": _fmt(_mean(forecast_errors)),
        "blend_rmse_c": _fmt(_rmse(blend_errors)),
        "model_avg_rmse_c": _fmt(_rmse(avg_errors)),
        "runtime_forecast_rmse_c": _fmt(_rmse(forecast_errors)),
        "blend_hit_rate_0_5c": _fmt(_hit_rate(blend_errors, 0.5)),
        "blend_hit_rate_1_0c": _fmt(_hit_rate(blend_errors, 1.0)),
        "blend_gain_vs_model_avg_mae_c": _fmt((avg_mae - blend_mae) if avg_mae is not None and blend_mae is not None else None),
        "blend_gain_vs_runtime_forecast_mae_c": _fmt((forecast_mae - blend_mae) if forecast_mae is not None and blend_mae is not None else None),
    }


def _error(predicted: Optional[float], actual: Optional[float]) -> Optional[float]:
    if predicted is None or actual is None:
        return None
    return round(predicted - actual, 4)


def _mae(errors: Sequence[float]) -> Optional[float]:
    if not errors:
        return None
    return sum(abs(error) for error in errors) / len(errors)


def _mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def _rmse(errors: Sequence[float]) -> Optional[float]:
    if not errors:
        return None
    return math.sqrt(sum(error * error for error in errors) / len(errors))


def _hit_rate(errors: Sequence[float], threshold: float) -> Optional[float]:
    if not errors:
        return None
    return sum(1 for error in errors if abs(error) <= threshold) / len(errors)


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _fmt(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def _fmt_abs(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return _fmt(abs(number))


def _minutes(value: Any) -> Optional[int]:
    text = str(value or "")
    if ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        return int(hour) * 60 + int(minute)
    except ValueError:
        return None


def _parse_dt(value: Any) -> datetime:
    text = str(value or "")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return datetime.min


def _pipe_flags(value: Any) -> str:
    if isinstance(value, list):
        return "|".join(str(item) for item in value)
    if isinstance(value, str):
        return value
    return ""


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    build_model_blending_walkforward_outputs(Path("."))
