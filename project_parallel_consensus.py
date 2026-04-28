"""Shadow forecast consensus engine for Tmax.

ARCH_TAG: shadow-analysis
ARCH_ROLE: parallel forecast consensus layer; never overrides live truth,
alerts, settlement, routing, or trading decisions.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from project_backtest_verification import load_source_verification_rows
from project_paths import BASE_DIR, data_file


CONSENSUS_VERSION = "v1"
CONSENSUS_HISTORY_FILE = data_file("parallel_consensus_forecast_history.jsonl")
CONSENSUS_REPORT_FILE = BASE_DIR / "reports" / "analysis" / "parallel_consensus_verification_summary.md"
CONSENSUS_ROWS_FILE = BASE_DIR / "reports" / "analysis" / "parallel_consensus_verification_rows.csv"


MODEL_WEIGHTS = {
    "ecmwf": 0.38,
    "ifs": 0.38,
    "aifs": 0.34,
    "gfs": 0.25,
    "gefs": 0.20,
    "icon": 0.22,
    "metoffice": 0.24,
    "ukmo": 0.24,
    "arpege": 0.22,
    "meteoblue": 0.20,
    "jma": 0.16,
    "cma": 0.14,
}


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


def _round(value: Any, digits: int = 1) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    return round(number, digits)


def _bounded(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _model_weight(name: str) -> float:
    key = str(name or "").lower()
    for token, weight in MODEL_WEIGHTS.items():
        if token in key:
            return weight
    return 0.10


def _model_pairs(model_maxes: Any) -> List[Tuple[str, float]]:
    if not isinstance(model_maxes, Mapping):
        return []
    pairs: List[Tuple[str, float]] = []
    for name, value in model_maxes.items():
        number = _safe_float(value)
        clean_name = str(name or "").strip()
        if number is None or not clean_name:
            continue
        pairs.append((clean_name, round(number, 2)))
    pairs.sort(key=lambda item: (-_model_weight(item[0]), item[0]))
    return pairs


def _weighted_mean(pairs: Iterable[Tuple[str, float]]) -> Optional[float]:
    weighted_total = 0.0
    weight_total = 0.0
    for name, value in pairs:
        weight = _model_weight(name)
        weighted_total += float(value) * weight
        weight_total += weight
    if weight_total <= 0:
        return None
    return weighted_total / weight_total


def _spread(values: List[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    return max(values) - min(values)


def _alignment(delta: Optional[float]) -> str:
    if delta is None:
        return "no_primary"
    if abs(delta) <= 0.4:
        return "aligned"
    if delta > 0:
        return "consensus_hotter"
    return "consensus_cooler"


def _infer_regime(factors: Mapping[str, Any], day_state_info: Mapping[str, Any], nowcast_info: Mapping[str, Any]) -> str:
    state = str(day_state_info.get("state") or "").lower()
    if "peak" in state and "lock" in state:
        return "peak_locked"
    if bool(factors.get("peak_locked")):
        return "peak_locked"
    if _safe_float(factors.get("ts_penalty")) not in (None, 0.0):
        return "convective_cap"
    if _safe_float(factors.get("sea_breeze_penalty")) not in (None, 0.0):
        return "sea_breeze_limited"
    if _safe_float(factors.get("cloud_penalty")) not in (None, 0.0):
        return "cloud_limited"
    if str(nowcast_info.get("status") or "").lower() in {"watch", "risk", "alert"}:
        return "nowcast_sensitive"
    if bool(factors.get("past_peak")):
        return "post_peak"
    if _safe_float(factors.get("clear_morning_bonus")):
        return "clear_warming"
    return "standard_warming"


def _local_adjustment(factors: Mapping[str, Any]) -> Tuple[float, Dict[str, Optional[float]], List[str]]:
    components = {
        "cloud_penalty": _safe_float(factors.get("cloud_penalty")),
        "wind_bonus": _safe_float(factors.get("wind_bonus")),
        "rain_penalty": _safe_float(factors.get("rain_penalty")),
        "sea_breeze_penalty": _safe_float(factors.get("sea_breeze_penalty")),
        "ts_penalty": _safe_float(factors.get("ts_penalty")),
        "visibility_penalty": _safe_float(factors.get("visibility_penalty")),
        "clear_morning_bonus": _safe_float(factors.get("clear_morning_bonus")),
        "growth_bias": _safe_float(factors.get("growth_bias")),
        "inversion_penalty": _safe_float(factors.get("inversion_penalty")),
        "bl_correction": _safe_float(factors.get("bl_correction")),
    }
    total = 0.0
    reason_codes: List[str] = []
    for key, value in components.items():
        if value is None or abs(value) < 0.05:
            continue
        # The primary path already applied these signals. The shadow layer uses
        # them as a light context correction, not as a second full adjustment.
        total += value * 0.35
        if value > 0:
            reason_codes.append(f"{key}_supports_upside")
        else:
            reason_codes.append(f"{key}_limits_upside")
    return _bounded(total, -1.2, 1.2), components, reason_codes


def build_parallel_consensus(
    *,
    station: str,
    primary_max: Any,
    primary_confidence: Any = None,
    model_maxes: Any = None,
    model_avg: Any = None,
    model_range: Any = None,
    taf_tx: Any = None,
    factors: Optional[Mapping[str, Any]] = None,
    nowcast_info: Optional[Mapping[str, Any]] = None,
    day_state_info: Optional[Mapping[str, Any]] = None,
    source_reliability_info: Optional[Mapping[str, Any]] = None,
    station_bias_c: Any = 0.0,
    current_temp: Any = None,
    day_max: Any = None,
) -> Dict[str, Any]:
    """Build a transparent, shadow-only consensus Tmax forecast.

    Confidence is expressed on the same 0-100 scale as the primary runtime
    confidence so downstream diagnostics can compare both values directly.
    """

    factors = dict(factors or {})
    nowcast_info = dict(nowcast_info or {})
    day_state_info = dict(day_state_info or {})
    source_reliability_info = dict(source_reliability_info or {})

    primary = _safe_float(primary_max)
    primary_conf = _safe_float(primary_confidence)
    pairs = _model_pairs(model_maxes)
    model_values = [value for _, value in pairs]
    raw_model_consensus = _weighted_mean(pairs)
    if raw_model_consensus is None:
        raw_model_consensus = _safe_float(model_avg)
        if raw_model_consensus is not None:
            pairs.append(("model_avg_fallback", raw_model_consensus))
            model_values.append(raw_model_consensus)

    taf_value = _safe_float(taf_tx or factors.get("taf_tx"))
    cluster_values = list(model_values)
    if taf_value is not None:
        cluster_values.append(taf_value)

    reason_codes: List[str] = []
    supporting_models = {name: round(value, 1) for name, value in pairs}
    if not pairs:
        reason_codes.append("limited_model_inputs")
    elif len(pairs) >= 3:
        reason_codes.append("multi_model_cluster")

    model_spread = _spread(model_values)
    cluster_spread = _spread(cluster_values)
    if model_spread is None:
        reason_codes.append("model_spread_unavailable")
    elif model_spread < 0.8:
        reason_codes.append("tight_model_cluster")
    elif model_spread < 1.8:
        reason_codes.append("moderate_model_spread")
    else:
        reason_codes.append("wide_model_spread")

    if raw_model_consensus is None:
        raw_model_consensus = primary
        reason_codes.append("primary_shadow_fallback_low_data")

    local_adjustment, local_components, local_reasons = _local_adjustment(factors)
    reason_codes.extend(local_reasons)

    bias_adjustment = _safe_float(station_bias_c) or 0.0
    bias_adjustment = _bounded(bias_adjustment * 0.35, -0.6, 0.6)
    if abs(bias_adjustment) >= 0.1:
        reason_codes.append("station_bias_applied")

    adjusted = raw_model_consensus
    if adjusted is not None:
        adjusted = adjusted + local_adjustment + bias_adjustment

    observed_floor = max(
        [value for value in (_safe_float(current_temp), _safe_float(day_max)) if value is not None],
        default=None,
    )
    if observed_floor is not None and adjusted is not None and adjusted < observed_floor:
        adjusted = observed_floor
        reason_codes.append("actual_max_floor_active")

    if bool(factors.get("peak_locked")) or str(day_state_info.get("state") or "").upper() == "PEAK_LOCKED":
        reason_codes.append("peak_locked_shadow_mode")

    delta_vs_primary = None
    if adjusted is not None and primary is not None:
        delta_vs_primary = adjusted - primary
        if abs(delta_vs_primary) >= 1.5:
            reason_codes.append("large_delta_vs_primary")
        elif abs(delta_vs_primary) >= 0.7:
            reason_codes.append("moderate_delta_vs_primary")

    if taf_value is not None and raw_model_consensus is not None:
        taf_delta = taf_value - raw_model_consensus
        if abs(taf_delta) >= 1.5:
            reason_codes.append("taf_conflicts_with_model_cluster")
        else:
            reason_codes.append("taf_supports_model_cluster")

    confidence = 62.0
    if len(pairs) >= 3:
        confidence += 6.0
    elif len(pairs) < 2:
        confidence -= 22.0

    if model_spread is None:
        confidence -= 10.0
    elif model_spread < 0.8:
        confidence += 16.0
    elif model_spread < 1.8:
        confidence += 4.0
    elif model_spread < 3.0:
        confidence -= 16.0
    else:
        confidence -= 28.0

    if delta_vs_primary is not None and abs(delta_vs_primary) >= 1.5:
        confidence -= 12.0
    elif delta_vs_primary is not None and abs(delta_vs_primary) <= 0.4:
        confidence += 5.0

    reliability_score = _safe_float(source_reliability_info.get("reliability_score"))
    if reliability_score is not None:
        if reliability_score >= 0.75:
            confidence += 4.0
            reason_codes.append("source_reliability_supports_consensus")
        elif reliability_score < 0.45:
            confidence -= 8.0
            reason_codes.append("source_reliability_limits_consensus")

    nowcast_status = str(nowcast_info.get("status") or "").lower()
    if nowcast_status in {"watch", "risk", "alert", "degraded"}:
        confidence -= 6.0
        reason_codes.append("nowcast_uncertainty_active")

    if "actual_max_floor_active" in reason_codes and bool(factors.get("past_peak")):
        confidence += 10.0

    if primary_conf is not None and primary_conf < 45:
        confidence -= 4.0
        reason_codes.append("primary_confidence_low")

    quality_flag = "ok"
    if not pairs:
        quality_flag = "low_data"
    elif model_spread is not None and model_spread >= 2.5:
        quality_flag = "conflict"
    if "actual_max_floor_active" in reason_codes and bool(factors.get("past_peak")):
        quality_flag = "locked_actual"

    raw_cluster_min = min(cluster_values) if cluster_values else raw_model_consensus
    raw_cluster_max = max(cluster_values) if cluster_values else raw_model_consensus
    raw_cluster_mean = mean(cluster_values) if cluster_values else raw_model_consensus

    return {
        "version": CONSENSUS_VERSION,
        "station": station,
        "consensus_max": _round(adjusted, 1),
        "consensus_confidence": round(_bounded(confidence, 5.0, 98.0), 1),
        "consensus_spread": _round(cluster_spread if cluster_spread is not None else model_spread, 1),
        "raw_cluster_min": _round(raw_cluster_min, 1),
        "raw_cluster_max": _round(raw_cluster_max, 1),
        "raw_cluster_mean": _round(raw_cluster_mean, 1),
        "alignment_with_primary": _alignment(delta_vs_primary),
        "delta_vs_primary": _round(delta_vs_primary, 1),
        "consensus_regime": _infer_regime(factors, day_state_info, nowcast_info),
        "consensus_quality_flag": quality_flag,
        "reason_codes": sorted(set(reason_codes)),
        "supporting_models": supporting_models,
        "adjustment_summary": {
            "local_adjustment_c": round(local_adjustment, 2),
            "station_bias_adjustment_c": round(bias_adjustment, 2),
            "observed_floor_c": _round(observed_floor, 1),
            "local_components": {key: _round(value, 2) for key, value in local_components.items()},
            "taf_tx_c": _round(taf_value, 1),
        },
        "raw_model_consensus": _round(raw_model_consensus, 1),
        "adjusted_consensus": _round(adjusted, 1),
        "primary_max": _round(primary, 1),
        "primary_confidence": _round(primary_conf, 1),
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def append_parallel_consensus_history(row: Mapping[str, Any], path: Optional[Path] = None) -> str:
    target = Path(path or CONSENSUS_HISTORY_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(row)
    row_id = payload.get("row_id") or "{date}:{station}:{issued}".format(
        date=payload.get("local_date") or "unknown",
        station=payload.get("station") or "unknown",
        issued=payload.get("forecast_timestamp_utc") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    payload["row_id"] = row_id
    with open(target, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_json_safe(payload), ensure_ascii=False, allow_nan=False) + "\n")
    return str(row_id)


def load_parallel_consensus_history(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = Path(path or CONSENSUS_HISTORY_FILE)
    if not target.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with open(target, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _truth_lookup(source_rows: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], float]:
    lookup: Dict[Tuple[str, str], float] = {}
    for row in source_rows:
        station = str(row.get("icao") or row.get("station") or "").strip()
        date = str(row.get("date_local") or row.get("local_date") or "").strip()
        truth = _safe_float(row.get("actual_daymax") or row.get("truth_max") or row.get("real_max"))
        if station and date and truth is not None:
            lookup[(station, date)] = truth
    return lookup


def build_parallel_consensus_verification_rows(
    *,
    history_rows: Optional[Iterable[Mapping[str, Any]]] = None,
    source_rows: Optional[Iterable[Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    history = [dict(row) for row in (history_rows if history_rows is not None else load_parallel_consensus_history())]
    source = list(source_rows if source_rows is not None else load_source_verification_rows())
    truth_by_key = _truth_lookup(source)

    selected: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in history:
        station = str(row.get("station") or row.get("icao") or "").strip()
        local_date = str(row.get("local_date") or row.get("date_local") or "").strip()
        if not station or not local_date:
            continue
        truth = _safe_float(row.get("truth_max") or row.get("actual_daymax"))
        if truth is None:
            truth = truth_by_key.get((station, local_date))
        if truth is None:
            continue
        primary = _safe_float(row.get("primary_predicted_max") or row.get("primary_max"))
        consensus = _safe_float(row.get("consensus_predicted_max") or row.get("consensus_max"))
        if primary is None or consensus is None:
            continue
        timestamp = str(row.get("forecast_timestamp_utc") or row.get("issued_at_utc") or "")
        closeout = bool(row.get("closeout_mode") or row.get("past_peak"))
        rank = (0 if closeout else 1, timestamp)
        key = (station, local_date)
        current = selected.get(key)
        current_rank = current.get("_rank") if current else None
        if current is None or rank > current_rank:
            primary_error = primary - truth
            consensus_error = consensus - truth
            winner = "tie"
            if abs(consensus_error) + 0.05 < abs(primary_error):
                winner = "consensus"
            elif abs(primary_error) + 0.05 < abs(consensus_error):
                winner = "primary"
            selected[key] = {
                "_rank": rank,
                "station": station,
                "local_date": local_date,
                "forecast_timestamp_utc": timestamp,
                "primary_predicted_max": round(primary, 2),
                "consensus_predicted_max": round(consensus, 2),
                "truth_max": round(truth, 2),
                "primary_error": round(primary_error, 3),
                "consensus_error": round(consensus_error, 3),
                "abs_error_primary": round(abs(primary_error), 3),
                "abs_error_consensus": round(abs(consensus_error), 3),
                "winner": winner,
                "consensus_regime": row.get("consensus_regime"),
                "consensus_spread": row.get("consensus_spread"),
                "consensus_quality_flag": row.get("consensus_quality_flag"),
                "reason_codes": ",".join(row.get("reason_codes") or []),
            }

    rows = []
    for row in selected.values():
        clean = dict(row)
        clean.pop("_rank", None)
        rows.append(clean)
    rows.sort(key=lambda item: (str(item.get("local_date") or ""), str(item.get("station") or "")))
    return rows


def _metric_summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "sample_size": 0,
            "primary_mae": None,
            "consensus_mae": None,
            "primary_bias": None,
            "consensus_bias": None,
            "consensus_win_rate": None,
            "primary_win_rate": None,
            "tie_rate": None,
        }
    primary_abs = [float(row["abs_error_primary"]) for row in rows]
    consensus_abs = [float(row["abs_error_consensus"]) for row in rows]
    primary_errors = [float(row["primary_error"]) for row in rows]
    consensus_errors = [float(row["consensus_error"]) for row in rows]
    total = len(rows)
    return {
        "sample_size": total,
        "primary_mae": round(mean(primary_abs), 3),
        "consensus_mae": round(mean(consensus_abs), 3),
        "primary_bias": round(mean(primary_errors), 3),
        "consensus_bias": round(mean(consensus_errors), 3),
        "consensus_win_rate": round(sum(1 for row in rows if row.get("winner") == "consensus") / total, 3),
        "primary_win_rate": round(sum(1 for row in rows if row.get("winner") == "primary") / total, 3),
        "tie_rate": round(sum(1 for row in rows if row.get("winner") == "tie") / total, 3),
    }


def build_parallel_consensus_verification_summary(
    *,
    history_rows: Optional[Iterable[Mapping[str, Any]]] = None,
    source_rows: Optional[Iterable[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    rows = build_parallel_consensus_verification_rows(history_rows=history_rows, source_rows=source_rows)
    by_station: Dict[str, List[Dict[str, Any]]] = {}
    by_regime: Dict[str, List[Dict[str, Any]]] = {}
    by_spread: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        by_station.setdefault(str(row.get("station") or "unknown"), []).append(row)
        by_regime.setdefault(str(row.get("consensus_regime") or "unknown"), []).append(row)
        spread = _safe_float(row.get("consensus_spread"))
        if spread is None:
            spread_bucket = "spread_unknown"
        elif spread < 0.8:
            spread_bucket = "spread_tight"
        elif spread < 1.8:
            spread_bucket = "spread_moderate"
        else:
            spread_bucket = "spread_wide"
        by_spread.setdefault(spread_bucket, []).append(row)

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "ready" if rows else "pending_30_day_window",
        "overall": _metric_summary(rows),
        "by_station": {key: _metric_summary(value) for key, value in sorted(by_station.items())},
        "by_regime": {key: _metric_summary(value) for key, value in sorted(by_regime.items())},
        "by_spread": {key: _metric_summary(value) for key, value in sorted(by_spread.items())},
        "rows": rows,
    }


def render_parallel_consensus_verification_report(summary: Mapping[str, Any]) -> str:
    overall = summary.get("overall") or {}
    lines = [
        "# Parallel Consensus Verification Summary",
        "",
        f"- Generated UTC: `{summary.get('generated_at_utc')}`",
        f"- Status: `{summary.get('status')}`",
        f"- Matched station-days: {overall.get('sample_size')}",
        f"- Primary MAE: {overall.get('primary_mae')}",
        f"- Consensus MAE: {overall.get('consensus_mae')}",
        f"- Primary bias: {overall.get('primary_bias')}",
        f"- Consensus bias: {overall.get('consensus_bias')}",
        f"- Consensus win rate: {overall.get('consensus_win_rate')}",
        "",
        "## Station Split",
        "",
        "| Station | N | Primary MAE | Consensus MAE | Consensus win rate |",
        "|---|---:|---:|---:|---:|",
    ]
    for station, metrics in (summary.get("by_station") or {}).items():
        lines.append(
            f"| {station} | {metrics.get('sample_size')} | {metrics.get('primary_mae')} | "
            f"{metrics.get('consensus_mae')} | {metrics.get('consensus_win_rate')} |"
        )
    lines.extend(
        [
            "",
            "## Regime Split",
            "",
            "| Regime | N | Primary MAE | Consensus MAE | Consensus win rate |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for regime, metrics in (summary.get("by_regime") or {}).items():
        lines.append(
            f"| {regime} | {metrics.get('sample_size')} | {metrics.get('primary_mae')} | "
            f"{metrics.get('consensus_mae')} | {metrics.get('consensus_win_rate')} |"
        )
    lines.extend(
        [
            "",
            "## Decision Rule After 30 Days",
            "",
            "- Promote only if consensus MAE is at least 0.2C better overall and does not degrade any core trading city by more than 0.2C.",
            "- Keep as backup if overall MAE is similar but it catches high-spread or regime-specific failures.",
            "- Reject or iterate if consensus MAE is worse by 0.2C or more, or if reason-code coverage is too sparse.",
            "",
        ]
    )
    return "\n".join(lines)


def write_parallel_consensus_verification_outputs(
    *,
    history_rows: Optional[Iterable[Mapping[str, Any]]] = None,
    source_rows: Optional[Iterable[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    summary = build_parallel_consensus_verification_summary(history_rows=history_rows, source_rows=source_rows)
    CONSENSUS_REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONSENSUS_REPORT_FILE.write_text(render_parallel_consensus_verification_report(summary), encoding="utf-8")
    rows = list(summary.get("rows") or [])
    CONSENSUS_ROWS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONSENSUS_ROWS_FILE, "w", encoding="utf-8", newline="") as fh:
        fieldnames = [
            "station",
            "local_date",
            "forecast_timestamp_utc",
            "primary_predicted_max",
            "consensus_predicted_max",
            "truth_max",
            "abs_error_primary",
            "abs_error_consensus",
            "winner",
            "consensus_regime",
            "consensus_spread",
            "consensus_quality_flag",
            "reason_codes",
        ]
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})
    return summary


if __name__ == "__main__":
    write_parallel_consensus_verification_outputs()
