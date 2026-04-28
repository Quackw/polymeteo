from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import (
    best_vs_last_signal,
    compute_metrics,
    confidence_bucket,
    load_station_thresholds,
    metric_or_blank,
    outcome_label_for_temp,
    pct,
    safe_float,
    write_csv,
)
from scripts.polymeteo_temperature_calibration_analysis import (
    build_intraday_temperature_rows,
    build_signal_audit,
    calibration_metrics,
    hours_to_peak_bucket,
    load_station_peak_hours,
    local_hour_bucket,
    parse_local_hour,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_targeted_backtest.md")
METRICS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_targeted_metrics.csv")
INTERVENTIONS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_targeted_interventions.csv")

CRITICAL_STATIONS = ("EDDM", "EGLC", "LTAC", "LTFM")
HIGH_CONFIDENCE_BUCKET = "75+"
MID_CONFIDENCE_BUCKET = "55-64"
COMPARISON_SET = (
    "baseline",
    "anti_overforecast_penalty",
    "confidence_cap",
    "station_correction",
    "best_to_last",
    "combined_minimal",
)


@dataclass(frozen=True)
class CalibrationProfile:
    overall_bias: float
    station_corrections: Dict[str, float]
    high_confidence_miscalibrated: bool
    train_rows: int
    train_days: int


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def enrich_station_day_rows(rows: Sequence[Dict], peak_hours: Dict[str, int]) -> List[Dict]:
    enriched: List[Dict] = []
    for row in rows:
        item = dict(row)
        local_hour = parse_local_hour(row.get("local_time"))
        peak_local = peak_hours.get(row.get("icao"))
        hours_to_peak = None
        if local_hour is not None and peak_local is not None:
            hours_to_peak = peak_local - local_hour
        item["local_hour_float"] = local_hour
        item["local_hour_bucket"] = local_hour_bucket(local_hour)
        item["station_peak_local"] = peak_local
        item["hours_to_peak"] = hours_to_peak
        item["hours_to_peak_bucket"] = hours_to_peak_bucket(hours_to_peak)
        item["past_peak"] = hours_to_peak is not None and hours_to_peak < 0
        item["peak_locked"] = bool(row.get("locked")) or (row.get("day_state") == "PEAK_LOCKED")
        item["peak_regime"] = "past_peak_or_locked" if item["past_peak"] or item["peak_locked"] else "pre_peak"
        freshness = row.get("freshness_bucket")
        safety_status = row.get("safetystatus")
        if freshness in {"unknown", "stale"} or safety_status in {None, "danger"} or not row.get("metar_source"):
            item["runtime_quality_proxy"] = "degraded_proxy"
        elif freshness == "aging" or safety_status == "caution":
            item["runtime_quality_proxy"] = "partial_proxy"
        else:
            item["runtime_quality_proxy"] = "fresh_proxy"
        if row.get("last_signal_contract") and row.get("best_signal_contract"):
            item["signal_agreement"] = (
                "same_contract"
                if row.get("last_signal_contract") == row.get("best_signal_contract")
                else "different_contract"
            )
        else:
            item["signal_agreement"] = "missing_signal"
        enriched.append(item)
    return enriched


def combined_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    temp_metrics = calibration_metrics(rows)
    decision_rows: List[Dict] = []
    for row in rows:
        decision_row = dict(row)
        if decision_row.get("error") is None and decision_row.get("forecast_error") is not None:
            decision_row["error"] = decision_row.get("forecast_error")
        decision_rows.append(decision_row)
    decision_metrics = compute_metrics(decision_rows)
    return {
        "n": temp_metrics["n"],
        "mae": temp_metrics["mae"],
        "bias": temp_metrics["bias"],
        "rmse": temp_metrics["rmse"],
        "median_absolute_error": temp_metrics["median_absolute_error"],
        "contract_hit_rate": temp_metrics["contract_hit_rate"],
        "overforecast_share": temp_metrics["overforecast_share"],
        "underforecast_share": temp_metrics["underforecast_share"],
        "exact_share": temp_metrics["exact_share"],
        "avg_confidence": temp_metrics["avg_confidence"],
        "avg_model_spread": temp_metrics["avg_model_spread"],
        "avg_headroom": temp_metrics["avg_headroom"],
        "buy_accuracy": decision_metrics["buy_accuracy"],
        "wait_accuracy": decision_metrics["wait_accuracy"],
        "no_trade_accuracy": decision_metrics["no_trade_accuracy"],
        "reduce_accuracy": decision_metrics["reduce_accuracy"],
    }


def build_metric_rows(rows: Sequence[Dict], scope: str) -> List[Dict]:
    result = [{"scope": scope, "segment": "overall", "segment_value": "all", **combined_metrics(rows)}]
    group_specs = [
        ("station", lambda row: row.get("icao")),
        ("local_hour", lambda row: row.get("local_hour_bucket")),
        ("hours_to_peak_bucket", lambda row: row.get("hours_to_peak_bucket")),
        ("peak_regime", lambda row: row.get("peak_regime")),
        ("confidence_bucket", lambda row: row.get("confidence_bucket")),
        ("safetystatus", lambda row: row.get("safetystatus")),
        ("safetypriority", lambda row: row.get("safetypriority")),
        ("locked", lambda row: row.get("locked")),
        ("consensusstatus", lambda row: row.get("consensus_status")),
        ("nowcaststatus", lambda row: row.get("nowcast_status")),
        ("boundaryriskstatus", lambda row: row.get("boundary_risk_status")),
        ("daystate", lambda row: row.get("day_state")),
        ("freshness_bucket", lambda row: row.get("freshness_bucket")),
        ("model_range_bucket", lambda row: row.get("model_range_bucket")),
        ("modelref", lambda row: row.get("modelref")),
        ("metar_source", lambda row: row.get("metar_source")),
        ("decision_source", lambda row: row.get("decision_source")),
        ("runtime_quality_proxy", lambda row: row.get("runtime_quality_proxy")),
        ("signal_agreement", lambda row: row.get("signal_agreement")),
    ]
    for segment, getter in group_specs:
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        for row in rows:
            value = getter(row)
            if value in (None, ""):
                continue
            grouped[str(value)].append(row)
        for value, scoped_rows in sorted(grouped.items()):
            result.append({"scope": scope, "segment": segment, "segment_value": value, **combined_metrics(scoped_rows)})
    return result


def build_bucket_rows(rows: Sequence[Dict], bucket_field: str, scope: str) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        value = row.get(bucket_field)
        if value in (None, ""):
            continue
        grouped[str(value)].append(row)
    result = []
    for value, scoped_rows in sorted(grouped.items()):
        result.append({"scope": scope, "segment": bucket_field, "segment_value": value, **combined_metrics(scoped_rows)})
    return result


def build_station_rows(rows: Sequence[Dict], scope: str) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        value = row.get("icao")
        if not value:
            continue
        grouped[str(value)].append(row)
    result = []
    for value, scoped_rows in sorted(grouped.items()):
        result.append({"scope": scope, "segment": "station", "segment_value": value, **combined_metrics(scoped_rows)})
    return result


def build_confidence_analysis_rows(rows: Sequence[Dict]) -> Dict[str, object]:
    bucket_rows = build_bucket_rows(rows, "confidence_bucket", "station_day_confidence")
    lookup = {row["segment_value"]: row for row in bucket_rows}
    high = lookup.get(HIGH_CONFIDENCE_BUCKET)
    mid = lookup.get(MID_CONFIDENCE_BUCKET)
    monotonic_mae_ok = None
    monotonic_hit_ok = None
    if high and mid and high.get("mae") is not None and mid.get("mae") is not None:
        monotonic_mae_ok = float(high["mae"]) <= float(mid["mae"])
    if high and mid and high.get("contract_hit_rate") is not None and mid.get("contract_hit_rate") is not None:
        monotonic_hit_ok = float(high["contract_hit_rate"]) >= float(mid["contract_hit_rate"])

    high_rows = [row for row in rows if row.get("confidence_bucket") == HIGH_CONFIDENCE_BUCKET]
    inflation_specs = [
        ("station", lambda row: row.get("icao")),
        ("boundaryriskstatus", lambda row: row.get("boundary_risk_status")),
        ("nowcaststatus", lambda row: row.get("nowcast_status")),
        ("freshness_bucket", lambda row: row.get("freshness_bucket")),
        ("model_range_bucket", lambda row: row.get("model_range_bucket")),
        ("peak_regime", lambda row: row.get("peak_regime")),
        ("runtime_quality_proxy", lambda row: row.get("runtime_quality_proxy")),
    ]
    inflation_rows: List[Dict] = []
    for segment, getter in inflation_specs:
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        for row in high_rows:
            value = getter(row)
            if value in (None, ""):
                continue
            grouped[str(value)].append(row)
        for value, scoped_rows in sorted(grouped.items()):
            inflation_rows.append(
                {
                    "scope": "high_confidence_inflation",
                    "segment": segment,
                    "segment_value": value,
                    **combined_metrics(scoped_rows),
                }
            )
    inflation_rows.sort(
        key=lambda row: (
            float(row["mae"]) if row.get("mae") is not None else -1.0,
            row["n"],
        ),
        reverse=True,
    )
    return {
        "bucket_rows": bucket_rows,
        "monotonic_mae_ok": monotonic_mae_ok,
        "monotonic_hit_ok": monotonic_hit_ok,
        "inflation_rows": inflation_rows,
    }


def parse_signal_payload_timestamp(payload: Optional[str]) -> Optional[datetime]:
    if not payload:
        return None
    try:
        data = json.loads(payload)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    value = data.get("timestamp_utc")
    if not value:
        return None
    for candidate in (str(value), str(value).replace("Z", "+00:00")):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    return None


def build_station_day_signal_staleness(rows: Sequence[Dict]) -> Dict[str, object]:
    comparable = []
    for row in rows:
        if not row.get("actual_contract") or not row.get("last_signal_contract") or not row.get("best_signal_contract"):
            continue
        best_time = parse_signal_payload_timestamp(row.get("bestsignal"))
        last_time = parse_signal_payload_timestamp(row.get("lastsignal"))
        comparable.append(
            {
                "best_older_than_last": bool(best_time and last_time and best_time < last_time),
                "best_hit": row.get("best_signal_contract") == row.get("actual_contract"),
                "last_hit": row.get("last_signal_contract") == row.get("actual_contract"),
                "best_edge": safe_float(row.get("best_signal_edge_pct")),
                "last_edge": safe_float(row.get("last_signal_edge_pct")),
            }
        )
    best_older = [row for row in comparable if row["best_older_than_last"]]
    best_older_and_worse = [
        row
        for row in best_older
        if row["last_hit"] and not row["best_hit"]
    ]
    higher_edge_but_worse = [
        row
        for row in comparable
        if (row.get("best_edge") or 0.0) > (row.get("last_edge") or 0.0) and row["last_hit"] and not row["best_hit"]
    ]
    return {
        "n": len(comparable),
        "best_older_than_last_n": len(best_older),
        "best_older_and_worse_n": len(best_older_and_worse),
        "best_higher_edge_but_worse_n": len(higher_edge_but_worse),
    }


def top_rows_by_overforecast(metric_rows: Sequence[Dict], scope: str, min_n: int = 2) -> List[Dict]:
    interesting = []
    for row in metric_rows:
        if row["scope"] != scope or row["segment"] == "overall":
            continue
        if row["n"] < min_n or row.get("overforecast_share") is None or row.get("bias") is None:
            continue
        interesting.append(row)
    interesting.sort(
        key=lambda row: (
            float(row["overforecast_share"]),
            abs(float(row["bias"])),
            row["n"],
        ),
        reverse=True,
    )
    return interesting[:15]


def fit_station_bias_corrections(train_rows: Sequence[Dict]) -> Dict[str, float]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in train_rows:
        if row.get("icao"):
            grouped[str(row["icao"])].append(row)
    corrections: Dict[str, float] = {}
    for station, rows in grouped.items():
        metrics = combined_metrics(rows)
        bias = metrics.get("bias")
        if metrics["n"] < 3 or bias is None:
            continue
        if float(bias) <= -0.25:
            corrections[station] = round(min(0.40, abs(float(bias)) * 0.5), 3)
    return corrections


def fit_calibration_profile(train_rows: Sequence[Dict]) -> CalibrationProfile:
    metrics = combined_metrics(train_rows)
    bucket_rows = {row["segment_value"]: row for row in build_bucket_rows(train_rows, "confidence_bucket", "train_confidence")}
    high = bucket_rows.get(HIGH_CONFIDENCE_BUCKET)
    mid = bucket_rows.get(MID_CONFIDENCE_BUCKET)
    high_conf_miscalibrated = False
    if high and mid:
        high_mae = high.get("mae")
        mid_mae = mid.get("mae")
        high_hit = high.get("contract_hit_rate")
        mid_hit = mid.get("contract_hit_rate")
        if high_mae is not None and mid_mae is not None and float(high_mae) > float(mid_mae):
            high_conf_miscalibrated = True
        if high_hit is not None and mid_hit is not None and float(high_hit) < float(mid_hit):
            high_conf_miscalibrated = True
    train_days = len({row.get("localdate") for row in train_rows if row.get("localdate")})
    return CalibrationProfile(
        overall_bias=float(metrics.get("bias") or 0.0),
        station_corrections=fit_station_bias_corrections(train_rows),
        high_confidence_miscalibrated=high_conf_miscalibrated,
        train_rows=len(train_rows),
        train_days=train_days,
    )


def row_risk_score(row: Dict) -> int:
    score = 0
    confidence = safe_float(row.get("confidence"))
    if confidence is not None and confidence >= 75:
        score += 1
    if safe_float(row.get("forecast_vs_model_avg")) is not None and float(row["forecast_vs_model_avg"]) > 1.0:
        score += 2
    if row.get("boundary_risk_status") == "high":
        score += 2
    if row.get("nowcast_status") == "high":
        score += 2
    if row.get("consensus_status") in {"local_hotspot", "insufficient_data"}:
        score += 1
    if row.get("freshness_bucket") in {"aging", "stale", "unknown"}:
        score += 1
    if row.get("peak_regime") == "past_peak_or_locked":
        score += 1
    return score


def median_anchor(values: Iterable[Optional[float]]) -> Optional[float]:
    nums = [float(value) for value in values if value is not None]
    if not nums:
        return None
    nums.sort()
    return median(nums)


def apply_temperature_variant(row: Dict, variant: str, profile: CalibrationProfile) -> float:
    predicted = safe_float(row.get("predictedmax"))
    if predicted is None:
        return float("nan")

    adjusted = float(predicted)
    risk_score = row_risk_score(row)

    if variant in {"station_correction", "combined_minimal"}:
        correction = profile.station_corrections.get(str(row.get("icao")))
        if correction:
            adjusted -= correction

    if variant in {"anti_overforecast_penalty", "combined_minimal"} and profile.overall_bias <= -0.20 and risk_score >= 2:
        penalty = min(0.45, 0.10 + abs(profile.overall_bias) * 0.50 + 0.05 * max(0, risk_score - 2))
        adjusted -= penalty

    if variant == "combined_minimal":
        headroom = safe_float(row.get("forecast_headroom"))
        uplift = safe_float(row.get("forecast_vs_model_avg"))
        anchor = median_anchor([safe_float(row.get("model_avg")), safe_float(row.get("observed_floor")), safe_float(row.get("metar_temp"))])
        if anchor is not None and adjusted > anchor and ((uplift is not None and uplift > 1.0) or (headroom is not None and headroom > 2.0)):
            adjusted -= min(0.35, max(0.0, adjusted - anchor) * 0.25)

    floor = safe_float(row.get("observed_floor"))
    if variant != "baseline" and floor is not None and adjusted < floor:
        adjusted = floor
    return round(adjusted, 3)


def apply_confidence_variant(row: Dict, variant: str, profile: CalibrationProfile) -> Tuple[Optional[float], str]:
    confidence = safe_float(row.get("confidence"))
    if confidence is None:
        return None, "unknown"
    adjusted = float(confidence)
    risk_score = row_risk_score(row)
    if variant in {"confidence_cap", "combined_minimal"} and profile.high_confidence_miscalibrated and adjusted >= 75:
        adjusted = min(adjusted, 64.0 if risk_score >= 2 else 74.0)
    return adjusted, confidence_bucket(adjusted)


def select_signal_for_variant(row: Dict, variant: str) -> Tuple[Optional[str], Optional[float], str]:
    if variant in {"best_to_last", "combined_minimal"} and row.get("last_signal_contract"):
        return row.get("last_signal_contract"), safe_float(row.get("last_signal_edge_pct")), "last"
    if row.get("best_signal_contract"):
        return row.get("best_signal_contract"), safe_float(row.get("best_signal_edge_pct")), "best"
    if row.get("last_signal_contract"):
        return row.get("last_signal_contract"), safe_float(row.get("last_signal_edge_pct")), "last_fallback"
    return None, None, "missing"


def transform_row_for_variant(row: Dict, variant: str, profile: CalibrationProfile, station_thresholds: Dict[str, List[float]]) -> Dict:
    transformed = dict(row)
    adjusted_max = apply_temperature_variant(row, variant, profile)
    transformed["variant"] = variant
    transformed["predictedmax_adjusted"] = adjusted_max
    transformed["forecast_error"] = (float(row["realmax"]) - adjusted_max) if row.get("realmax") is not None else None
    transformed["error"] = transformed["forecast_error"]
    thresholds = station_thresholds.get(str(row.get("icao"))) or []
    transformed["predicted_contract_adjusted"] = outcome_label_for_temp(adjusted_max, thresholds)
    transformed["contract_hit"] = (
        transformed["predicted_contract_adjusted"] == row.get("actual_contract")
        if row.get("actual_contract")
        else None
    )
    adjusted_confidence, adjusted_bucket = apply_confidence_variant(row, variant, profile)
    transformed["confidence_adjusted"] = adjusted_confidence
    transformed["confidence_bucket_adjusted"] = adjusted_bucket
    transformed["confidence_bucket"] = adjusted_bucket
    selected_contract, selected_edge, selected_source = select_signal_for_variant(row, variant)
    transformed["selected_signal_contract"] = selected_contract
    transformed["selected_signal_edge_pct"] = selected_edge
    transformed["selected_signal_source"] = selected_source
    transformed["selected_signal_hit"] = (
        selected_contract == row.get("actual_contract")
        if selected_contract and row.get("actual_contract")
        else None
    )
    return transformed


def build_walk_forward_splits(rows: Sequence[Dict], min_train_days: int = 2) -> List[Tuple[List[Dict], List[Dict], str]]:
    dates = sorted({str(row["localdate"]) for row in rows if row.get("localdate")})
    folds = []
    for idx in range(min_train_days, len(dates)):
        eval_date = dates[idx]
        train_rows = [row for row in rows if str(row.get("localdate")) < eval_date]
        eval_rows = [row for row in rows if str(row.get("localdate")) == eval_date]
        if not train_rows or not eval_rows:
            continue
        folds.append((train_rows, eval_rows, eval_date))
    return folds


def evaluate_variants(rows: Sequence[Dict], station_thresholds: Dict[str, List[float]]) -> Dict[str, List[Dict]]:
    splits = build_walk_forward_splits(rows)
    outputs = {variant: [] for variant in COMPARISON_SET}
    for train_rows, eval_rows, eval_date in splits:
        profile = fit_calibration_profile(train_rows)
        for variant in COMPARISON_SET:
            for row in eval_rows:
                transformed = transform_row_for_variant(row, variant, profile, station_thresholds)
                transformed["train_rows"] = profile.train_rows
                transformed["train_days"] = profile.train_days
                transformed["eval_date"] = eval_date
                outputs[variant].append(transformed)
    return outputs


def selected_signal_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    comparable = [row for row in rows if row.get("selected_signal_hit") is not None]
    if not comparable:
        return {"selected_signal_n": 0, "selected_signal_hit_rate": None, "selected_signal_avg_edge": None}
    return {
        "selected_signal_n": len(comparable),
        "selected_signal_hit_rate": mean([1.0 if row["selected_signal_hit"] else 0.0 for row in comparable]),
        "selected_signal_avg_edge": mean([safe_float(row.get("selected_signal_edge_pct")) for row in comparable if row.get("selected_signal_edge_pct") is not None]),
    }


def confidence_bucket_lookup(rows: Sequence[Dict]) -> Dict[str, Dict]:
    return {row["segment_value"]: row for row in build_bucket_rows(rows, "confidence_bucket_adjusted", "variant_confidence")}


def station_metric_lookup(rows: Sequence[Dict]) -> Dict[str, Dict]:
    return {row["segment_value"]: row for row in build_station_rows(rows, "variant_station")}


def build_acceptance_gate(
    variant: str,
    baseline_metrics: Dict[str, Optional[float]],
    variant_metrics: Dict[str, Optional[float]],
    baseline_rows: Sequence[Dict],
    variant_rows: Sequence[Dict],
) -> Dict[str, object]:
    if variant == "baseline":
        return {
            "variant": variant,
            "bias_improved": None,
            "overforecast_reduced": None,
            "contract_hit_guard": None,
            "confidence_guard": None,
            "critical_station_guard": None,
            "critical_station_delta_summary": "",
            "signal_guard": None,
            "accepted_candidate": None,
            "gate_reason": "reference",
        }
    baseline_conf = confidence_bucket_lookup(baseline_rows)
    variant_conf = confidence_bucket_lookup(variant_rows)
    baseline_stations = station_metric_lookup(baseline_rows)
    variant_stations = station_metric_lookup(variant_rows)
    bias_improved = None
    if baseline_metrics.get("bias") is not None and variant_metrics.get("bias") is not None:
        bias_improved = abs(float(variant_metrics["bias"])) < abs(float(baseline_metrics["bias"]))
    overforecast_reduced = None
    if baseline_metrics.get("overforecast_share") is not None and variant_metrics.get("overforecast_share") is not None:
        overforecast_reduced = float(variant_metrics["overforecast_share"]) < float(baseline_metrics["overforecast_share"])
    contract_hit_guard = None
    if baseline_metrics.get("contract_hit_rate") is not None and variant_metrics.get("contract_hit_rate") is not None:
        contract_hit_guard = float(variant_metrics["contract_hit_rate"]) >= float(baseline_metrics["contract_hit_rate"]) - 0.02
    confidence_guard = None
    high = variant_conf.get(HIGH_CONFIDENCE_BUCKET)
    mid = variant_conf.get(MID_CONFIDENCE_BUCKET)
    if variant in {"confidence_cap", "combined_minimal"}:
        if not high:
            confidence_guard = True
        elif high.get("mae") is not None and mid and mid.get("mae") is not None and high.get("contract_hit_rate") is not None and mid.get("contract_hit_rate") is not None:
            confidence_guard = float(high["mae"]) <= float(mid["mae"]) and float(high["contract_hit_rate"]) >= float(mid["contract_hit_rate"])
        else:
            confidence_guard = False
    critical_station_guard = True
    critical_station_notes: List[str] = []
    for station in CRITICAL_STATIONS:
        base_station = baseline_stations.get(station)
        var_station = variant_stations.get(station)
        if not base_station or not var_station or base_station.get("mae") is None or var_station.get("mae") is None:
            continue
        delta = float(var_station["mae"]) - float(base_station["mae"])
        critical_station_notes.append(f"{station}:{delta:+.2f}")
        if delta > 0.10:
            critical_station_guard = False
    baseline_signal = selected_signal_metrics(baseline_rows)
    variant_signal = selected_signal_metrics(variant_rows)
    signal_guard = None
    if variant in {"best_to_last", "combined_minimal"}:
        if baseline_signal.get("selected_signal_hit_rate") is not None and variant_signal.get("selected_signal_hit_rate") is not None:
            signal_guard = float(variant_signal["selected_signal_hit_rate"]) > float(baseline_signal["selected_signal_hit_rate"])
        else:
            signal_guard = False

    accept = True
    accept_reasons = []
    if variant in {"anti_overforecast_penalty", "station_correction", "combined_minimal"}:
        if bias_improved is not True:
            accept = False
            accept_reasons.append("bias_not_improved")
        if overforecast_reduced is not True:
            accept = False
            accept_reasons.append("overforecast_not_reduced")
    if contract_hit_guard is False:
        accept = False
        accept_reasons.append("contract_hit_guard_failed")
    if confidence_guard is False:
        accept = False
        accept_reasons.append("confidence_guard_failed")
    if critical_station_guard is False:
        accept = False
        accept_reasons.append("critical_station_regression")
    if signal_guard is False:
        accept = False
        accept_reasons.append("signal_guard_failed")

    return {
        "variant": variant,
        "bias_improved": bias_improved,
        "overforecast_reduced": overforecast_reduced,
        "contract_hit_guard": contract_hit_guard,
        "confidence_guard": confidence_guard,
        "critical_station_guard": critical_station_guard,
        "critical_station_delta_summary": ", ".join(critical_station_notes),
        "signal_guard": signal_guard,
        "accepted_candidate": accept,
        "gate_reason": "ok" if accept else ",".join(accept_reasons),
    }


def build_intervention_specs() -> List[Dict[str, str]]:
    return [
        {
            "variant": "anti_overforecast_penalty",
            "hypothesis": "Мягкий penalty в upside-risk режимах снимет системное завышение пика без заметного урона hit-rate.",
            "expected_effect": "bias ближе к нулю, ниже overforecast share.",
            "risk": "можно получить лишний underforecast на спокойных днях, если penalty станет слишком широким.",
            "must_improve": "bias, overforecast share",
            "must_not_worsen": "contract hit-rate, critical station MAE",
        },
        {
            "variant": "confidence_cap",
            "hypothesis": "Сейчас 75+ переоценён; cap/rebucket должен убрать ложный high-confidence без смены температуры.",
            "expected_effect": "high-confidence bucket перестанет выглядеть хуже mid-confidence.",
            "risk": "можно слишком агрессивно обнулить полезный high-confidence сегмент.",
            "must_improve": "confidence monotonicity, high bucket quality",
            "must_not_worsen": "temperature quality materially",
        },
        {
            "variant": "station_correction",
            "hypothesis": "Часть negative bias локальна по станциям и лечится небольшим additive correction.",
            "expected_effect": "station MAE/bias improve на слабых ICAO.",
            "risk": "мало данных по части станций; коррекция может переобучиться.",
            "must_improve": "station bias on repeated weak stations",
            "must_not_worsen": "overall contract hit-rate, stations with small n",
        },
        {
            "variant": "best_to_last",
            "hypothesis": "last_signal лучше отражает поздний контекст и должен выигрывать у stale best snapshots.",
            "expected_effect": "selected_signal hit-rate выше baseline-best.",
            "risk": "на ранних днях last может быть слишком шумным.",
            "must_improve": "selected signal hit-rate",
            "must_not_worsen": "temperature metrics",
        },
        {
            "variant": "combined_minimal",
            "hypothesis": "Малое сочетание bias correction + penalty + confidence cap + signal change даст устойчивое улучшение без broad retune.",
            "expected_effect": "bias и overforecast лучше baseline, confidence cleaner, signal selection safer.",
            "risk": "улучшение может оказаться fragile на малой истории.",
            "must_improve": "bias, overforecast share, confidence quality, selected signal quality",
            "must_not_worsen": "contract hit-rate, critical station MAE",
        },
    ]


def format_percent(value: Optional[float]) -> str:
    if value is None:
        return ""
    return metric_or_blank(pct(value), 1)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def render_report(
    intraday_rows: Sequence[Dict],
    station_day_rows: Sequence[Dict],
    analysis_metric_rows: Sequence[Dict],
    confidence_analysis: Dict[str, object],
    station_signal_audit: Dict[str, object],
    intraday_signal_audit: Dict[str, object],
    signal_staleness: Dict[str, object],
    intervention_specs: Sequence[Dict[str, str]],
    variant_rows: Dict[str, List[Dict]],
    variant_comparison: Sequence[Dict],
    acceptance_rows: Sequence[Dict],
    rejected_interventions: Sequence[str],
) -> str:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in analysis_metric_rows}
    overall = lookup.get(("station_day_temperature", "overall", "all")) or {}
    station_rows = [
        row for row in analysis_metric_rows
        if row["scope"] == "station_day_temperature" and row["segment"] == "station"
    ]
    station_rows.sort(key=lambda row: abs(float(row["bias"])) if row.get("bias") is not None else 0.0, reverse=True)
    overforecast_rows = top_rows_by_overforecast(analysis_metric_rows, "station_day_temperature")
    confidence_rows = confidence_analysis["bucket_rows"]
    high_inflation_rows = confidence_analysis["inflation_rows"][:10]

    lines = [
        "# Temperature Calibration Analysis + Targeted Backtest",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Baseline Recap",
        "",
        f"- Final station-day closeouts: **{len(station_day_rows)}**",
        f"- Intraday matched rows: **{len(intraday_rows)}**",
        f"- Daily MAE baseline: **{metric_or_blank(overall.get('mae'))}°C**",
        f"- Daily bias baseline: **{metric_or_blank(overall.get('bias'))}°C**",
        f"- Daily RMSE baseline: **{metric_or_blank(overall.get('rmse'))}°C**",
        f"- Daily median abs error baseline: **{metric_or_blank(overall.get('median_absolute_error'))}°C**",
        f"- Daily contract hit-rate baseline: **{format_percent(overall.get('contract_hit_rate'))}%**",
        f"- Daily overforecast share baseline: **{format_percent(overall.get('overforecast_share'))}%**",
        "",
        "Baseline подтверждает системное завышение пика: bias отрицательный, overforecast идёт в одну сторону, а high-confidence bucket не выглядит лучше mid-confidence.",
        "",
        "## Calibration Analysis",
        "",
        "### Bias decomposition hotspots",
        "",
        render_table(
            ["Segment", "Value", "n", "Bias", "MAE", "RMSE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment"],
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["rmse"]),
                    format_percent(row["contract_hit_rate"]),
                    format_percent(row["overforecast_share"]),
                ]
                for row in overforecast_rows
            ],
        ),
        "",
        "### Confidence analysis",
        "",
        render_table(
            ["Bucket", "n", "Bias", "MAE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    format_percent(row["contract_hit_rate"]),
                    format_percent(row["overforecast_share"]),
                ]
                for row in confidence_rows
            ],
        ),
        "",
        f"- Monotonicity by MAE: **{'ok' if confidence_analysis['monotonic_mae_ok'] else 'failed'}**",
        f"- Monotonicity by hit-rate: **{'ok' if confidence_analysis['monotonic_hit_ok'] else 'failed'}**",
        "",
        "### High-confidence inflation hotspots",
        "",
        render_table(
            ["Segment", "Value", "n", "Bias", "MAE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment"],
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    format_percent(row["contract_hit_rate"]),
                    format_percent(row["overforecast_share"]),
                ]
                for row in high_inflation_rows
            ],
        ),
        "",
        "### Station analysis",
        "",
        render_table(
            ["Station", "n", "Bias", "MAE", "RMSE", "Hit-rate", "Overforecast", "Note"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["rmse"]),
                    format_percent(row["contract_hit_rate"]),
                    format_percent(row["overforecast_share"]),
                    (
                        "station correction justified"
                        if row["n"] >= 3 and row.get("bias") is not None and float(row["bias"]) <= -0.25
                        else "keep under watch"
                    ),
                ]
                for row in station_rows
            ],
        ),
        "",
        "## Best-vs-Last Audit",
        "",
        f"- Station-day comparable rows: **{station_signal_audit.get('n', 0)}**",
        f"- Station-day best hit-rate: **{format_percent(station_signal_audit.get('best_hit_rate'))}%**",
        f"- Station-day last hit-rate: **{format_percent(station_signal_audit.get('last_hit_rate'))}%**",
        f"- Intraday comparable rows: **{intraday_signal_audit.get('n', 0)}**",
        f"- Intraday best hit-rate: **{format_percent(intraday_signal_audit.get('best_hit_rate'))}%**",
        f"- Intraday last hit-rate: **{format_percent(intraday_signal_audit.get('last_hit_rate'))}%**",
        f"- Best older than last: **{signal_staleness.get('best_older_than_last_n', 0)} / {signal_staleness.get('n', 0)}**",
        f"- Best older and worse than last: **{signal_staleness.get('best_older_and_worse_n', 0)}**",
        f"- Higher-edge best but worse outcome: **{signal_staleness.get('best_higher_edge_but_worse_n', 0)}**",
        "",
        "Вывод: best_signal нельзя автоматически считать superior ranking signal. На closeout-срезе last_signal чаще ближе к факту, а часть best snapshots просто старее и живёт на переоценённом edge.",
        "",
        "## Intervention Proposals",
        "",
    ]
    lines.extend(
        [
            f"### `{item['variant']}`\n"
            f"- Гипотеза: {item['hypothesis']}\n"
            f"- Ожидаемый эффект: {item['expected_effect']}\n"
            f"- Риск: {item['risk']}\n"
            f"- Должно улучшиться: {item['must_improve']}\n"
            f"- Нельзя ухудшить: {item['must_not_worsen']}\n"
            for item in intervention_specs
        ]
    )
    lines.extend(
        [
            "## Targeted Backtest Results",
            "",
            f"- Comparison set size: **{len(COMPARISON_SET)} variants**",
            f"- Walk-forward evaluation dates: **{len(build_walk_forward_splits(station_day_rows))}**",
            "- Параметры не подбирались сеткой: использованы только заранее зафиксированные small interventions.",
            "- Baseline в таблице ниже считается только на walk-forward evaluation subset, а не на полном frozen dataset.",
            "",
            render_table(
                ["Variant", "n", "MAE", "Bias", "RMSE", "Hit-rate", "Overforecast", "High-conf note", "Selected signal hit"],
                [
                    [
                        row["variant"],
                        row["n"],
                        metric_or_blank(row["mae"]),
                        metric_or_blank(row["bias"]),
                        metric_or_blank(row["rmse"]),
                        format_percent(row["contract_hit_rate"]),
                        format_percent(row["overforecast_share"]),
                        row["high_confidence_status"],
                        format_percent(row["selected_signal_hit_rate"]),
                    ]
                    for row in variant_comparison
                ],
            ),
            "",
            "### Acceptance gate summary",
            "",
            render_table(
                ["Variant", "Bias", "Overforecast", "Hit guard", "Confidence", "Critical stations", "Signal", "Accepted", "Reason"],
                [
                    [
                        row["variant"],
                        row["bias_improved"],
                        row["overforecast_reduced"],
                        row["contract_hit_guard"],
                        row["confidence_guard"],
                        row["critical_station_guard"],
                        row["signal_guard"],
                        row["accepted_candidate"],
                        row["gate_reason"],
                    ]
                    for row in acceptance_rows
                ],
            ),
            "",
            "## Rejected Interventions And Why",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in rejected_interventions])
    lines.extend(
        [
            "",
            "## Recommended Next Step",
            "",
        ]
    )
    accepted_variants = [row for row in acceptance_rows if row.get("variant") != "baseline" and row.get("accepted_candidate")]
    if accepted_variants:
        first = accepted_variants[0]["variant"]
        lines.append(f"1. Запустить shadow replay для **`{first}`** на тех же snapshots и сравнить его с baseline на следующем накопленном блоке дней до любых правок production logic.")
    else:
        lines.append("1. Не внедрять calibration change в runtime: сначала накопить ещё station-day истории и повторить тот же walk-forward pass без расширения comparison set.")
    lines.append("2. Зафиксировать regression suite для calibration primitives и только потом переходить к точечной правке temperature layer; trading thresholds пока не трогать.")
    return "\n".join(lines) + "\n"


def build_variant_comparison_rows(variant_rows: Dict[str, List[Dict]]) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    baseline_rows = variant_rows["baseline"]
    baseline_metrics = combined_metrics(baseline_rows)
    comparison_rows: List[Dict] = []
    acceptance_rows: List[Dict] = []
    station_delta_rows: List[Dict] = []
    baseline_signal = selected_signal_metrics(baseline_rows)
    baseline_station_lookup = station_metric_lookup(baseline_rows)
    for variant in COMPARISON_SET:
        rows = variant_rows[variant]
        metrics = combined_metrics(rows)
        signal_metrics = selected_signal_metrics(rows)
        conf_lookup = confidence_bucket_lookup(rows)
        high = conf_lookup.get(HIGH_CONFIDENCE_BUCKET)
        mid = conf_lookup.get(MID_CONFIDENCE_BUCKET)
        if not high:
            high_conf_status = "75+ capped away"
        elif high.get("mae") is not None and mid and mid.get("mae") is not None:
            high_conf_status = (
                "75+ <= 55-64"
                if float(high["mae"]) <= float(mid["mae"])
                else "75+ worse than 55-64"
            )
        else:
            high_conf_status = "insufficient"
        comparison_rows.append(
            {
                "variant": variant,
                **metrics,
                **signal_metrics,
                "selected_signal_hit_rate_delta_vs_best": (
                    None
                    if baseline_signal.get("selected_signal_hit_rate") is None or signal_metrics.get("selected_signal_hit_rate") is None
                    else float(signal_metrics["selected_signal_hit_rate"]) - float(baseline_signal["selected_signal_hit_rate"])
                ),
                "high_confidence_status": high_conf_status,
            }
        )
        acceptance_rows.append(build_acceptance_gate(variant, baseline_metrics, metrics, baseline_rows, rows))
        variant_station_lookup = station_metric_lookup(rows)
        for station in CRITICAL_STATIONS:
            base_station = baseline_station_lookup.get(station)
            var_station = variant_station_lookup.get(station)
            if not base_station or not var_station:
                continue
            station_delta_rows.append(
                {
                    "table": "variant_station_delta",
                    "variant": variant,
                    "station": station,
                    "baseline_mae": base_station.get("mae"),
                    "variant_mae": var_station.get("mae"),
                    "mae_delta": (
                        None
                        if base_station.get("mae") is None or var_station.get("mae") is None
                        else float(var_station["mae"]) - float(base_station["mae"])
                    ),
                    "baseline_bias": base_station.get("bias"),
                    "variant_bias": var_station.get("bias"),
                    "bias_delta": (
                        None
                        if base_station.get("bias") is None or var_station.get("bias") is None
                        else float(var_station["bias"]) - float(base_station["bias"])
                    ),
                    "n": var_station.get("n"),
                }
            )
    return comparison_rows, acceptance_rows, station_delta_rows


def build_artifact_metric_rows(
    analysis_metric_rows: Sequence[Dict],
    confidence_analysis: Dict[str, object],
    variant_rows: Dict[str, List[Dict]],
    station_delta_rows: Sequence[Dict],
) -> List[Dict]:
    rows: List[Dict] = []
    for row in analysis_metric_rows:
        rows.append({"table": "analysis_metrics", **row})
    for row in confidence_analysis["inflation_rows"]:
        rows.append({"table": "confidence_inflation", **row})
    for variant, scoped_rows in variant_rows.items():
        rows.append({"table": "variant_overall", "variant": variant, **combined_metrics(scoped_rows)})
        for bucket_row in build_bucket_rows(scoped_rows, "confidence_bucket_adjusted", "variant_confidence"):
            rows.append({"table": "variant_confidence_bucket", "variant": variant, **bucket_row})
        for station_row in build_station_rows(scoped_rows, "variant_station"):
            rows.append({"table": "variant_station", "variant": variant, **station_row})
    rows.extend(station_delta_rows)
    return rows


def build_rejected_interventions() -> List[str]:
    return [
        "Жёсткий глобальный downward shift отклонён: слишком тупой инструмент, который легко маскирует bias ценой локальных underforecast.",
        "Широкий grid search по penalties/caps отклонён: comparison set должен оставаться маленьким и понятным, иначе риск backtest overfitting слишком высок.",
        "Standalone shrinkage к current temp / floor отклонён как отдельный вариант: слишком fragile и поэтому оставлен только внутри combined_minimal.",
        "Отдельный station-only fix для EDDM отклонён на этой стадии: по станции пока слишком мало closeout observations для уверенного самостоятельного rule.",
    ]


def run_targeted_backtest(repo_root: Path) -> Dict[str, object]:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(repo_root)
    peak_hours = load_station_peak_hours(repo_root)
    station_thresholds = load_station_thresholds(repo_root)
    station_day_rows = enrich_station_day_rows(station_day_rows, peak_hours)
    analysis_metric_rows = build_metric_rows(station_day_rows, "station_day_temperature")
    confidence_analysis = build_confidence_analysis_rows(station_day_rows)
    station_signal_audit = best_vs_last_signal(station_day_rows)
    intraday_signal_audit = build_signal_audit(intraday_rows)
    signal_staleness = build_station_day_signal_staleness(station_day_rows)
    intervention_specs = build_intervention_specs()
    variant_rows = evaluate_variants(station_day_rows, station_thresholds)
    variant_comparison, acceptance_rows, station_delta_rows = build_variant_comparison_rows(variant_rows)
    rejected_interventions = build_rejected_interventions()
    report = render_report(
        intraday_rows=intraday_rows,
        station_day_rows=station_day_rows,
        analysis_metric_rows=analysis_metric_rows,
        confidence_analysis=confidence_analysis,
        station_signal_audit=station_signal_audit,
        intraday_signal_audit=intraday_signal_audit,
        signal_staleness=signal_staleness,
        intervention_specs=intervention_specs,
        variant_rows=variant_rows,
        variant_comparison=variant_comparison,
        acceptance_rows=acceptance_rows,
        rejected_interventions=rejected_interventions,
    )
    artifact_metric_rows = build_artifact_metric_rows(
        analysis_metric_rows=analysis_metric_rows,
        confidence_analysis=confidence_analysis,
        variant_rows=variant_rows,
        station_delta_rows=station_delta_rows,
    )
    return {
        "intraday_rows": intraday_rows,
        "station_day_rows": station_day_rows,
        "analysis_metric_rows": analysis_metric_rows,
        "confidence_analysis": confidence_analysis,
        "station_signal_audit": station_signal_audit,
        "intraday_signal_audit": intraday_signal_audit,
        "signal_staleness": signal_staleness,
        "intervention_specs": intervention_specs,
        "variant_rows": variant_rows,
        "variant_comparison": variant_comparison,
        "acceptance_rows": acceptance_rows,
        "artifact_metric_rows": artifact_metric_rows,
        "report": report,
        "rejected_interventions": rejected_interventions,
    }


def main() -> None:
    result = run_targeted_backtest(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    metrics_path = REPO_ROOT / METRICS_CSV_PATH
    interventions_path = REPO_ROOT / INTERVENTIONS_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(metrics_path, result["artifact_metric_rows"])
    intervention_rows = [{"table": "variant_comparison", **row} for row in result["variant_comparison"]]
    intervention_rows.extend({"table": "acceptance_gate", **row} for row in result["acceptance_rows"])
    write_csv(interventions_path, intervention_rows)
    print(f"Wrote {report_path}")
    print(f"Wrote {metrics_path}")
    print(f"Wrote {interventions_path}")


if __name__ == "__main__":
    main()
