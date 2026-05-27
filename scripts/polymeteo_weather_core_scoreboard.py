#!/usr/bin/env python3
from __future__ import annotations

"""Weather-core scoreboard for Polymeteo.

Report-only layer: evaluates the weather forecast core without using Polymarket
prices. The market can be a price tag later, but this module answers a cleaner
question first: how often did the weather core pick the right Tmax bucket?
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_INPUT_PATH = BASE_DIR / "data" / "weather_core_feature_log.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_scoreboard.md"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_scoreboard.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_scoreboard_latest.json"
DEFAULT_WEIGHTS_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_method_weights.json"

STRICT_TRUTH_STATUSES = {
    "direct_observation",
    "market_confirmed",
    "wu_history_finalized",
    "finalized",
}
STRICT_CONTRACT_STATUSES = {
    "market_confirmed",
    "finalized",
    "resolved",
}
STRICT_LADDERS = {
    "market_confirmed",
    "confirmed",
}


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def is_strict_truth(row: Mapping[str, Any]) -> bool:
    truth_status = str(row.get("truth_status") or "")
    contract_status = str(row.get("truth_contract_status") or "")
    ladder = str(row.get("temperature_decision_ladder") or "")
    resolution_status = str(row.get("resolution_status") or "")
    if truth_status in STRICT_TRUTH_STATUSES:
        return True
    if contract_status in STRICT_CONTRACT_STATUSES:
        return True
    if ladder in STRICT_LADDERS:
        return True
    return "direct_observation" in resolution_status or "finalized" in resolution_status


def truth_max(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("truth_max_c") if row.get("truth_max_c") is not None else row.get("truth_bucket"))


def prediction_values(row: Mapping[str, Any]) -> Dict[str, Optional[float]]:
    forecast = safe_float(row.get("forecast_final_max_c") if row.get("forecast_final_max_c") is not None else row.get("forecast_max_c"))
    corrected_forecast = safe_float(row.get("corrected_forecast_max_c"))
    model = safe_float(row.get("model_avg_c"))
    if forecast is not None and model is not None:
        core = (forecast + model) / 2.0
    else:
        core = forecast if forecast is not None else model
    if corrected_forecast is not None and model is not None:
        corrected_core = (corrected_forecast + model) / 2.0
    else:
        corrected_core = corrected_forecast if corrected_forecast is not None else None
    return {
        "forecast": forecast,
        "corrected_forecast": corrected_forecast,
        "model_avg": model,
        "core_blend": core,
        "corrected_core_blend": corrected_core,
    }


def snapshot_key(row: Mapping[str, Any]) -> Tuple[str, str, str]:
    return (
        str(row.get("timestamp_utc") or ""),
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
    )


def unique_weather_snapshots(rows: Sequence[Mapping[str, Any]], *, strict_only: bool = True) -> List[Mapping[str, Any]]:
    by_key: Dict[Tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        if not row.get("icao") or not row.get("local_date"):
            continue
        if truth_max(row) is None:
            continue
        if strict_only and not is_strict_truth(row):
            continue
        if all(value is None for value in prediction_values(row).values()):
            continue
        key = snapshot_key(row)
        if key not in by_key:
            by_key[key] = row
            continue
        previous = by_key[key]
        previous_score = sum(value is not None for value in prediction_values(previous).values())
        current_score = sum(value is not None for value in prediction_values(row).values())
        if current_score > previous_score:
            by_key[key] = row
    return sorted(by_key.values(), key=lambda item: snapshot_key(item))


def weather_core_rows(rows: Sequence[Mapping[str, Any]], *, strict_only: bool = True) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    for row in unique_weather_snapshots(rows, strict_only=strict_only):
        truth = truth_max(row)
        truth_bucket = round_half_up(row.get("truth_bucket") if row.get("truth_bucket") is not None else truth)
        if truth is None or truth_bucket is None:
            continue
        for method, prediction in prediction_values(row).items():
            if prediction is None:
                continue
            pred_bucket = round_half_up(prediction)
            if pred_bucket is None:
                continue
            result.append(
                {
                    "method": method,
                    "timestamp_utc": row.get("timestamp_utc"),
                    "local_date": row.get("local_date"),
                    "local_time": row.get("local_time"),
                    "icao": str(row.get("icao") or "").upper(),
                    "city": row.get("city"),
                    "season": row.get("season") or "unknown",
                    "month": row.get("month") or "unknown",
                    "time_segment": row.get("time_segment") or "unknown",
                    "day_state": row.get("day_state") or "unknown",
                    "source_quality_grade": row.get("source_quality_grade") or "unknown",
                    "truth_max_c": truth,
                    "truth_bucket": float(truth_bucket),
                    "prediction_c": prediction,
                    "prediction_bucket": float(pred_bucket),
                    "error_c": prediction - truth,
                    "bucket_error": pred_bucket - truth_bucket,
                }
            )
    return result


def mean(values: Sequence[float]) -> Optional[float]:
    return (sum(values) / len(values)) if values else None


def pct(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def fmt(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}"


def metrics(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "n": 0,
            "mae_c": None,
            "bias_c": None,
            "exact_bucket_hit_rate": None,
            "within_one_bucket_rate": None,
            "over_bucket_rate": None,
            "under_bucket_rate": None,
            "upper_neighbor_error_rate": None,
            "severe_miss_rate": None,
        }
    errors = [float(row["error_c"]) for row in rows]
    bucket_errors = [int(row["bucket_error"]) for row in rows]
    return {
        "n": len(rows),
        "mae_c": mean([abs(value) for value in errors]),
        "bias_c": mean(errors),
        "exact_bucket_hit_rate": sum(1 for value in bucket_errors if value == 0) / len(bucket_errors),
        "within_one_bucket_rate": sum(1 for value in bucket_errors if abs(value) <= 1) / len(bucket_errors),
        "over_bucket_rate": sum(1 for value in bucket_errors if value > 0) / len(bucket_errors),
        "under_bucket_rate": sum(1 for value in bucket_errors if value < 0) / len(bucket_errors),
        "upper_neighbor_error_rate": sum(1 for value in bucket_errors if value == 1) / len(bucket_errors),
        "severe_miss_rate": sum(1 for value in bucket_errors if abs(value) >= 2) / len(bucket_errors),
    }


def metric_status(row: Mapping[str, Any]) -> str:
    n = int(row.get("n") or 0)
    hit = safe_float(row.get("exact_bucket_hit_rate"))
    within_one = safe_float(row.get("within_one_bucket_rate"))
    mae = safe_float(row.get("mae_c"))
    severe = safe_float(row.get("severe_miss_rate"))
    bias = safe_float(row.get("bias_c"))
    if n < 20:
        return "learning"
    if hit is not None and hit >= 0.60 and (within_one or 0.0) >= 0.90 and (mae or 9.0) <= 0.75:
        return "strong"
    if severe is not None and severe >= 0.20:
        return "unstable"
    if bias is not None and bias >= 0.55:
        return "overheated"
    if bias is not None and bias <= -0.55:
        return "cold_bias"
    if hit is not None and hit < 0.42:
        return "noisy"
    return "watch"


def group_metrics(rows: Sequence[Mapping[str, Any]], *, segment: str) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        method = str(row.get("method") or "unknown")
        if segment == "overall":
            value = "all"
        else:
            value = str(row.get(segment) or "unknown")
        grouped[(method, value)].append(row)
    result: List[Dict[str, Any]] = []
    for (method, value), scoped_rows in sorted(grouped.items()):
        metric = {
            "method": method,
            "segment": segment,
            "segment_value": value,
            **metrics(scoped_rows),
        }
        metric["status"] = metric_status(metric)
        result.append(metric)
    return result


def build_metric_rows(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    for segment in ("overall", "icao", "season", "month", "day_state", "time_segment", "source_quality_grade"):
        result.extend(group_metrics(rows, segment=segment))
    return result


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "method",
        "segment",
        "segment_value",
        "n",
        "mae_c",
        "bias_c",
        "exact_bucket_hit_rate",
        "within_one_bucket_rate",
        "over_bucket_rate",
        "under_bucket_rate",
        "upper_neighbor_error_rate",
        "severe_miss_rate",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def method_overall(metric_rows: Sequence[Mapping[str, Any]], method: str) -> Dict[str, Any]:
    for row in metric_rows:
        if row.get("method") == method and row.get("segment") == "overall":
            return dict(row)
    return {"method": method, "segment": "overall", "segment_value": "all", **metrics([]), "status": "learning"}


def city_map(metric_rows: Sequence[Mapping[str, Any]], method: str = "core_blend") -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    for row in metric_rows:
        if row.get("method") != method or row.get("segment") != "icao":
            continue
        icao = str(row.get("segment_value") or "").upper()
        result[icao] = {
            "n": row.get("n"),
            "mae_c": row.get("mae_c"),
            "bias_c": row.get("bias_c"),
            "exact_bucket_hit_rate": row.get("exact_bucket_hit_rate"),
            "within_one_bucket_rate": row.get("within_one_bucket_rate"),
            "over_bucket_rate": row.get("over_bucket_rate"),
            "under_bucket_rate": row.get("under_bucket_rate"),
            "upper_neighbor_error_rate": row.get("upper_neighbor_error_rate"),
            "severe_miss_rate": row.get("severe_miss_rate"),
            "status": row.get("status"),
        }
    return result


def city_method_recommendations(metric_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in metric_rows:
        if row.get("segment") != "icao":
            continue
        method = str(row.get("method") or "")
        if method not in {"forecast", "model_avg", "core_blend"}:
            continue
        grouped[str(row.get("segment_value") or "").upper()].append(row)

    result: Dict[str, Dict[str, Any]] = {}
    for icao, rows in grouped.items():
        candidates = [row for row in rows if int(row.get("n") or 0) >= 20 and safe_float(row.get("mae_c")) is not None]
        if not candidates:
            continue
        best = min(
            candidates,
            key=lambda row: (
                float(row.get("mae_c") or 99.0),
                -float(row.get("exact_bucket_hit_rate") or 0.0),
                float(row.get("severe_miss_rate") or 1.0),
            ),
        )
        forecast = next((row for row in candidates if row.get("method") == "forecast"), None)
        core = next((row for row in candidates if row.get("method") == "core_blend"), None)
        best_mae = safe_float(best.get("mae_c"))
        forecast_mae = safe_float(forecast.get("mae_c")) if forecast else None
        core_mae = safe_float(core.get("mae_c")) if core else None
        if best.get("method") == "forecast":
            read = "forecast лучше blend; не усреднять вслепую"
        elif best.get("method") == "model_avg":
            read = "model_avg лучше forecast; модели дают полезный якорь"
        else:
            read = "blend помогает; можно держать смешанное ядро"
        result[icao] = {
            "recommended_method": best.get("method"),
            "n": best.get("n"),
            "mae_c": best_mae,
            "exact_bucket_hit_rate": best.get("exact_bucket_hit_rate"),
            "severe_miss_rate": best.get("severe_miss_rate"),
            "forecast_mae_c": forecast_mae,
            "core_blend_mae_c": core_mae,
            "mae_gain_vs_forecast_c": (forecast_mae - best_mae) if forecast_mae is not None and best_mae is not None else None,
            "mae_gain_vs_core_blend_c": (core_mae - best_mae) if core_mae is not None and best_mae is not None else None,
            "read": read,
        }
    return result


def method_confidence_label(item: Mapping[str, Any]) -> str:
    n = int(item.get("n") or 0)
    hit = safe_float(item.get("exact_bucket_hit_rate"))
    mae = safe_float(item.get("mae_c"))
    severe = safe_float(item.get("severe_miss_rate"))
    if n < 50:
        return "learning"
    if hit is not None and hit >= 0.60 and (mae or 99.0) <= 0.75 and (severe or 1.0) <= 0.10:
        return "strong"
    if severe is not None and severe >= 0.25:
        return "unstable"
    if hit is not None and hit < 0.40:
        return "watch"
    return "usable"


def method_weight_vector(recommended_method: str) -> Dict[str, float]:
    if recommended_method == "core_blend":
        return {"forecast": 0.50, "model_avg": 0.50}
    if recommended_method == "model_avg":
        return {"forecast": 0.25, "model_avg": 0.75}
    return {"forecast": 0.85, "model_avg": 0.15}


def build_method_weights_payload(
    metric_rows: Sequence[Mapping[str, Any]],
    *,
    generated_at: Optional[str] = None,
) -> Dict[str, Any]:
    recommendations = city_method_recommendations(metric_rows)
    cities: Dict[str, Dict[str, Any]] = {}
    for icao, item in sorted(recommendations.items()):
        method = str(item.get("recommended_method") or "forecast")
        confidence = method_confidence_label(item)
        city_payload = {
            "recommended_method": method,
            "confidence": confidence,
            "weights": method_weight_vector(method),
            "n": item.get("n"),
            "mae_c": item.get("mae_c"),
            "exact_bucket_hit_rate": item.get("exact_bucket_hit_rate"),
            "severe_miss_rate": item.get("severe_miss_rate"),
            "forecast_mae_c": item.get("forecast_mae_c"),
            "core_blend_mae_c": item.get("core_blend_mae_c"),
            "mae_gain_vs_forecast_c": item.get("mae_gain_vs_forecast_c"),
            "mae_gain_vs_core_blend_c": item.get("mae_gain_vs_core_blend_c"),
            "read": item.get("read"),
            "mode": "shadow_only",
        }
        if confidence == "unstable":
            city_payload["operator_note"] = "WAIT-heavy: ядро нестабильно, цена рынка не должна лечить прогноз."
        elif method == "forecast":
            city_payload["operator_note"] = "forecast primary: модели держим как контроль, не усредняем вслепую."
        elif method == "core_blend":
            city_payload["operator_note"] = "blend allowed: forecast и model_avg исторически дополняют друг друга."
        else:
            city_payload["operator_note"] = "model anchor allowed: model_avg исторически полезнее forecast."
        cities[icao] = city_payload
    return {
        "status": "ok",
        "generated_at_utc": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "shadow_only",
        "description": "Weather-core BMA-lite starter weights. Polymarket prices are not used.",
        "cities": cities,
    }


def sorted_city_rows(metric_rows: Sequence[Mapping[str, Any]], method: str = "core_blend") -> List[Dict[str, Any]]:
    rows = [
        dict(row)
        for row in metric_rows
        if row.get("method") == method and row.get("segment") == "icao" and int(row.get("n") or 0) >= 10
    ]
    rows.sort(key=lambda row: (float(row.get("mae_c") or 99.0), -float(row.get("exact_bucket_hit_rate") or 0.0)))
    return rows


def problem_read(row: Mapping[str, Any]) -> str:
    bias = safe_float(row.get("bias_c")) or 0.0
    severe = safe_float(row.get("severe_miss_rate")) or 0.0
    upper = safe_float(row.get("upper_neighbor_error_rate")) or 0.0
    hit = safe_float(row.get("exact_bucket_hit_rate")) or 0.0
    if bias >= 0.55:
        return "завышает температуру"
    if bias <= -0.55:
        return "занижает температуру"
    if severe >= 0.20:
        return "много промахов на 2+ бакета"
    if upper >= 0.25:
        return "часто ловит верхнего соседа"
    if hit < 0.42:
        return "шумный exact bucket"
    return "наблюдать"


def problem_action(row: Mapping[str, Any]) -> str:
    read = problem_read(row)
    if "завышает" in read:
        return "держать WAIT-heavy; применять холодную поправку только в shadow"
    if "занижает" in read:
        return "проверить недобор прогрева; не резать верх без live подтверждения"
    if "2+ бакета" in read:
        return "искать источник промаха: время пика, облачность, source divergence"
    if "верхнего соседа" in read:
        return "усилить boundary trap и требовать raw/WU подтверждение следующего градуса"
    if "exact" in read:
        return "не усиливать BUY; копить уроки и калибровать bucket probabilities"
    return "копить данные"


def problem_queue(metric_rows: Sequence[Mapping[str, Any]], method: str = "core_blend") -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    for row in metric_rows:
        if row.get("method") != method:
            continue
        segment = str(row.get("segment") or "")
        if segment not in {"icao", "day_state", "time_segment", "source_quality_grade", "month"}:
            continue
        n = int(row.get("n") or 0)
        if n < 10:
            continue
        hit = safe_float(row.get("exact_bucket_hit_rate")) or 0.0
        severe = safe_float(row.get("severe_miss_rate")) or 0.0
        upper = safe_float(row.get("upper_neighbor_error_rate")) or 0.0
        bias_abs = abs(safe_float(row.get("bias_c")) or 0.0)
        severity_score = severe * 3.0 + bias_abs + upper + max(0.0, 0.45 - hit)
        if severity_score < 0.65 and row.get("status") not in {"unstable", "overheated", "cold_bias", "noisy"}:
            continue
        item = dict(row)
        item["read"] = problem_read(row)
        item["action"] = problem_action(row)
        item["severity_score"] = severity_score
        candidates.append(item)
    candidates.sort(
        key=lambda row: (
            -float(row.get("severity_score") or 0.0),
            str(row.get("segment") or ""),
            str(row.get("segment_value") or ""),
        )
    )
    return candidates


def render_report(
    *,
    input_path: Path,
    snapshot_count: int,
    row_count: int,
    metric_rows: Sequence[Mapping[str, Any]],
) -> str:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    core = method_overall(metric_rows, "core_blend")
    forecast = method_overall(metric_rows, "forecast")
    model = method_overall(metric_rows, "model_avg")
    city_rows = sorted_city_rows(metric_rows, "core_blend")
    recommendations = city_method_recommendations(metric_rows)
    queue_rows = problem_queue(metric_rows, "core_blend")
    weak_rows = sorted(
        city_rows,
        key=lambda row: (
            -float(row.get("severe_miss_rate") or 0.0),
            -abs(float(row.get("bias_c") or 0.0)),
            float(row.get("exact_bucket_hit_rate") or 0.0),
        ),
    )

    lines = [
        "# Weather Core Scoreboard",
        "",
        f"- Generated at UTC: `{generated_at}`.",
        f"- Input: `{input_path}`.",
        "- Mode: **weather-only / report-only**. Polymarket prices are not used.",
        "- Preferred input is `weather_core_feature_log.jsonl`, the market-free feature log.",
        f"- Unique strict weather snapshots: `{snapshot_count}`.",
        f"- Scored rows: `{row_count}` across forecast/model/core methods.",
        "",
        "## Overall",
        "",
        "| Method | Rows | MAE | Bias | Exact bucket | ±1 bucket | Over | Under | Severe miss | Status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    corrected_forecast = method_overall(metric_rows, "corrected_forecast")
    corrected_core = method_overall(metric_rows, "corrected_core_blend")
    for row in (core, corrected_core, forecast, corrected_forecast, model):
        lines.append(
            f"| `{row['method']}` | {row['n']} | {fmt(row.get('mae_c'), 2)}°C | "
            f"{fmt(row.get('bias_c'), 2)}°C | {pct(row.get('exact_bucket_hit_rate'))} | "
            f"{pct(row.get('within_one_bucket_rate'))} | {pct(row.get('over_bucket_rate'))} | "
            f"{pct(row.get('under_bucket_rate'))} | {pct(row.get('severe_miss_rate'))} | {row.get('status')} |"
        )

    lines.extend(
        [
            "",
            "## City Scoreboard: Core Blend",
            "",
            "| City | Rows | MAE | Bias | Exact bucket | ±1 bucket | Upper-neighbor error | Severe miss | Status |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in city_rows:
        lines.append(
            f"| `{row['segment_value']}` | {row['n']} | {fmt(row.get('mae_c'), 2)}°C | "
            f"{fmt(row.get('bias_c'), 2)}°C | {pct(row.get('exact_bucket_hit_rate'))} | "
            f"{pct(row.get('within_one_bucket_rate'))} | {pct(row.get('upper_neighbor_error_rate'))} | "
            f"{pct(row.get('severe_miss_rate'))} | {row.get('status')} |"
        )

    lines.extend(
        [
            "",
            "## BMA-lite Starter: Best Weather Method by City",
            "",
            "| City | Recommended | MAE | Exact bucket | Gain vs forecast | Read |",
            "| --- | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for icao, item in sorted(recommendations.items(), key=lambda kv: (str(kv[1].get("recommended_method")), kv[0])):
        lines.append(
            f"| `{icao}` | `{item.get('recommended_method')}` | {fmt(item.get('mae_c'), 2)}°C | "
            f"{pct(item.get('exact_bucket_hit_rate'))} | {fmt(item.get('mae_gain_vs_forecast_c'), 2)}°C | "
            f"{item.get('read')} |"
        )

    lines.extend(
        [
            "",
            "## Problem Queue: What To Fix First",
            "",
            "| Segment | Value | Rows | Bias | Exact bucket | Upper neighbor | Severe miss | Read | Action |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for row in queue_rows[:12]:
        lines.append(
            f"| `{row.get('segment')}` | `{row.get('segment_value')}` | {row.get('n')} | "
            f"{fmt(row.get('bias_c'), 2)}°C | {pct(row.get('exact_bucket_hit_rate'))} | "
            f"{pct(row.get('upper_neighbor_error_rate'))} | {pct(row.get('severe_miss_rate'))} | "
            f"{row.get('read')} | {row.get('action')} |"
        )

    lines.extend(
        [
            "",
            "## Weak Spots",
            "",
            "| City | Rows | Bias | Exact bucket | Severe miss | Read |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in weak_rows[:8]:
        bias = safe_float(row.get("bias_c")) or 0.0
        if bias >= 0.55:
            read = "ядро завышает"
        elif bias <= -0.55:
            read = "ядро занижает"
        elif (safe_float(row.get("severe_miss_rate")) or 0.0) >= 0.20:
            read = "много промахов на 2+ бакета"
        elif (safe_float(row.get("exact_bucket_hit_rate")) or 0.0) < 0.42:
            read = "шумный exact bucket"
        else:
            read = "watch"
        lines.append(
            f"| `{row['segment_value']}` | {row['n']} | {fmt(row.get('bias_c'), 2)}°C | "
            f"{pct(row.get('exact_bucket_hit_rate'))} | {pct(row.get('severe_miss_rate'))} | {read} |"
        )

    lines.extend(
        [
            "",
            "## Practical Read",
            "- `core_blend` is the current weather-core proxy: forecast and model average, with no market price.",
            "- Exact bucket hit rate tells whether the weather core names the right Polymarket degree.",
            "- Bias tells seasonal/city drift: positive means the core is too warm, negative means too cold.",
            "- Severe miss rate is the safety alarm: this city/regime should stay WAIT-heavy until explained.",
            "- Next step: use this scoreboard to build city/season weights, still in shadow mode.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_weather_core_scoreboard(
    *,
    input_path: Path = DEFAULT_INPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    weights_path: Path = DEFAULT_WEIGHTS_PATH,
) -> Dict[str, Any]:
    raw_rows = load_jsonl(input_path)
    unique_rows = unique_weather_snapshots(raw_rows, strict_only=True)
    scored_rows = weather_core_rows(raw_rows, strict_only=True)
    metric_rows = build_metric_rows(scored_rows)

    write_csv(metric_rows, csv_path)
    report = render_report(
        input_path=input_path,
        snapshot_count=len(unique_rows),
        row_count=len(scored_rows),
        metric_rows=metric_rows,
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    payload = {
        "status": "ok",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_path": str(input_path),
        "report_path": str(report_path),
        "csv_path": str(csv_path),
        "strict_snapshot_count": len(unique_rows),
        "scored_row_count": len(scored_rows),
        "overall": {
            "core_blend": method_overall(metric_rows, "core_blend"),
            "corrected_core_blend": method_overall(metric_rows, "corrected_core_blend"),
            "forecast": method_overall(metric_rows, "forecast"),
            "corrected_forecast": method_overall(metric_rows, "corrected_forecast"),
            "model_avg": method_overall(metric_rows, "model_avg"),
        },
        "core_city_metrics": city_map(metric_rows, "core_blend"),
        "city_method_recommendations": city_method_recommendations(metric_rows),
        "problem_queue": problem_queue(metric_rows, "core_blend")[:25],
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    weights_payload = build_method_weights_payload(metric_rows, generated_at=payload.get("generated_at_utc"))
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(json.dumps(weights_payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    payload["weights_path"] = str(weights_path)
    return payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build weather-core scoreboard without market prices.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS_PATH)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    result = run_weather_core_scoreboard(
        input_path=args.input,
        report_path=args.report,
        csv_path=args.csv,
        json_path=args.json,
        weights_path=args.weights,
    )
    core = result.get("overall", {}).get("core_blend", {})
    hit = core.get("exact_bucket_hit_rate")
    hit_text = f"{float(hit) * 100:.1f}%" if hit is not None else "n/a"
    print(
        "weather_core_scoreboard "
        f"status={result.get('status')} snapshots={result.get('strict_snapshot_count')} "
        f"core_hit={hit_text} report={result.get('report_path')}"
    )


if __name__ == "__main__":
    main()
