from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Dict, List, Optional, Sequence

from scripts.polymeteo_backtest_post_analysis import compute_metrics, run_analysis, safe_float
from scripts.polymeteo_temperature_calibration_analysis import (
    calibration_metrics,
    forecast_uplift_bucket,
    headroom_bucket,
    hours_to_peak_bucket,
    load_station_peak_hours,
    local_hour_bucket,
    parse_local_hour,
)


CONFIDENCE_ORDER = ["<55", "55-64", "65-74", "75+"]


def _median(values: Sequence[float]) -> Optional[float]:
    cleaned = [float(value) for value in values if value is not None]
    if not cleaned:
        return None
    return median(cleaned)


def build_station_day_calibration_rows(repo_root) -> List[Dict]:
    result = run_analysis(repo_root)
    peak_hours = load_station_peak_hours(repo_root)
    rows: List[Dict] = []

    for base in result["station_day_rows"]:
        row = dict(base)
        local_hour_float = parse_local_hour(base.get("local_time"))
        peak_local = peak_hours.get(base.get("icao"))
        hours_to_peak = (peak_local - local_hour_float) if peak_local is not None and local_hour_float is not None else None
        past_peak = hours_to_peak is not None and hours_to_peak < 0
        peak_locked = bool(base.get("locked")) or (base.get("day_state_final") or base.get("daystate")) == "PEAK_LOCKED"

        observed_floor = max(
            safe_float(base.get("metar_temp")) or float("-inf"),
            safe_float(base.get("observed_daymax")) or float("-inf"),
        )
        if observed_floor == float("-inf"):
            observed_floor = None

        forecast = safe_float(base.get("predictedmax"))
        model_avg = safe_float(base.get("model_avg"))
        forecast_headroom = forecast - observed_floor if forecast is not None and observed_floor is not None else None
        forecast_vs_model_avg = forecast - model_avg if forecast is not None and model_avg is not None else None

        freshness_bucket = base.get("freshness_bucket") or "unknown"
        safety_status = base.get("safetystatus") or "unknown"
        if freshness_bucket in {"stale", "unknown"} or safety_status in {"danger", "unknown"} or base.get("metar_source") in {None, "None"}:
            runtime_quality_proxy = "degraded_proxy"
        elif freshness_bucket == "aging" or safety_status == "caution":
            runtime_quality_proxy = "partial_proxy"
        else:
            runtime_quality_proxy = "healthy_proxy"

        best_contract = base.get("best_signal_contract_final") or base.get("best_signal_contract")
        last_contract = base.get("last_signal_contract_final") or base.get("last_signal_contract")
        if best_contract and last_contract:
            signal_agreement = "same_contract" if best_contract == last_contract else "different_contract"
        else:
            signal_agreement = "missing_signal"

        row.update(
            {
                "forecast_error": safe_float(base.get("error")),
                "abs_error": abs(float(base["error"])) if base.get("error") is not None else None,
                "overforecast": base.get("error") is not None and float(base["error"]) < 0,
                "underforecast": base.get("error") is not None and float(base["error"]) > 0,
                "local_hour_float": local_hour_float,
                "local_hour_bucket": local_hour_bucket(local_hour_float),
                "station_peak_local": peak_local,
                "hours_to_peak": hours_to_peak,
                "hours_to_peak_bucket": hours_to_peak_bucket(hours_to_peak),
                "past_peak": past_peak,
                "peak_locked": peak_locked,
                "peak_regime": "past_peak_or_locked" if past_peak or peak_locked else "pre_peak",
                "observed_floor": observed_floor,
                "forecast_headroom": forecast_headroom,
                "forecast_headroom_bucket": headroom_bucket(forecast_headroom),
                "forecast_vs_model_avg": forecast_vs_model_avg,
                "forecast_uplift_bucket": forecast_uplift_bucket(forecast_vs_model_avg),
                "consensus_status": base.get("consensus_status_final") or base.get("consensusstatus"),
                "nowcast_status": base.get("nowcast_status_final") or base.get("nowcaststatus"),
                "boundary_risk_status": base.get("boundary_risk_status_final") or base.get("boundaryriskstatus"),
                "day_state": base.get("day_state_final") or base.get("daystate"),
                "runtime_quality_proxy": runtime_quality_proxy,
                "signal_agreement": signal_agreement,
                "best_signal_contract_effective": best_contract,
                "last_signal_contract_effective": last_contract,
                "best_signal_edge_effective": safe_float(base.get("best_signal_edge_pct_final")) or safe_float(base.get("best_signal_edge_pct")),
                "last_signal_edge_effective": safe_float(base.get("last_signal_edge_pct_final")) or safe_float(base.get("last_signal_edge_pct")),
            }
        )
        rows.append(row)

    rows.sort(key=lambda item: (item["localdate"], item["icao"]))
    return rows


def extended_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    calib = calibration_metrics(rows)
    compute_ready = []
    for row in rows:
        item = dict(row)
        item["error"] = row.get("forecast_error") if row.get("forecast_error") is not None else row.get("error")
        compute_ready.append(item)
    decision = compute_metrics(compute_ready)
    return {
        **calib,
        "buy_accuracy": decision.get("buy_accuracy"),
        "wait_accuracy": decision.get("wait_accuracy"),
        "no_trade_accuracy": decision.get("no_trade_accuracy"),
        "reduce_accuracy": decision.get("reduce_accuracy"),
    }


def build_extended_metric_rows(rows: Sequence[Dict], scope: str) -> List[Dict]:
    result = [{"scope": scope, "segment": "overall", "segment_value": "all", **extended_metrics(rows)}]
    group_specs = [
        ("station", lambda row: row.get("icao")),
        ("local_hour", lambda row: row.get("local_hour_bucket")),
        ("hours_to_peak_bucket", lambda row: row.get("hours_to_peak_bucket")),
        ("peak_regime", lambda row: row.get("peak_regime")),
        ("confidence_bucket", lambda row: row.get("confidence_bucket")),
        ("safetypriority", lambda row: row.get("safetypriority")),
        ("safetystatus", lambda row: row.get("safetystatus") or "unknown"),
        ("locked", lambda row: row.get("locked")),
        ("consensusstatus", lambda row: row.get("consensus_status")),
        ("nowcaststatus", lambda row: row.get("nowcast_status")),
        ("boundaryriskstatus", lambda row: row.get("boundary_risk_status")),
        ("daystate", lambda row: row.get("day_state")),
        ("metar_source", lambda row: row.get("metar_source") or "unknown"),
        ("decision_source", lambda row: row.get("decision_source") or "unknown"),
        ("freshness_bucket", lambda row: row.get("freshness_bucket")),
        ("model_range_bucket", lambda row: row.get("model_range_bucket")),
        ("runtime_quality_proxy", lambda row: row.get("runtime_quality_proxy")),
        ("signal_agreement", lambda row: row.get("signal_agreement")),
        ("uplift_bucket", lambda row: row.get("forecast_uplift_bucket")),
        ("headroom_bucket", lambda row: row.get("forecast_headroom_bucket")),
    ]
    for segment, getter in group_specs:
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        for row in rows:
            value = getter(row)
            if value in (None, ""):
                continue
            grouped[str(value)].append(row)
        for value, scoped_rows in sorted(grouped.items()):
            result.append({"scope": scope, "segment": segment, "segment_value": value, **extended_metrics(scoped_rows)})
    return result


def confidence_bucket_table(rows: Sequence[Dict]) -> Dict[str, Dict[str, Optional[float]]]:
    table: Dict[str, Dict[str, Optional[float]]] = {}
    for bucket in CONFIDENCE_ORDER:
        scoped = [row for row in rows if row.get("confidence_bucket") == bucket]
        if not scoped:
            continue
        table[bucket] = extended_metrics(scoped)
    return table


def confidence_monotonicity(confidence_table: Dict[str, Dict[str, Optional[float]]]) -> Dict[str, object]:
    ordered = [(bucket, confidence_table[bucket]) for bucket in CONFIDENCE_ORDER if bucket in confidence_table]
    mae_pairs = []
    hit_pairs = []
    for index in range(len(ordered) - 1):
        left_bucket, left = ordered[index]
        right_bucket, right = ordered[index + 1]
        if left.get("mae") is not None and right.get("mae") is not None:
            mae_pairs.append((left_bucket, right_bucket, float(left["mae"]) >= float(right["mae"])))
        if left.get("contract_hit_rate") is not None and right.get("contract_hit_rate") is not None:
            hit_pairs.append((left_bucket, right_bucket, float(left["contract_hit_rate"]) <= float(right["contract_hit_rate"])))

    mae_monotonic = all(flag for _, _, flag in mae_pairs) if mae_pairs else None
    hit_monotonic = all(flag for _, _, flag in hit_pairs) if hit_pairs else None
    return {
        "mae_monotonic": mae_monotonic,
        "hit_monotonic": hit_monotonic,
        "mae_pairs": mae_pairs,
        "hit_pairs": hit_pairs,
    }


def top_overforecast_segments(metric_rows: Sequence[Dict], scope: str, min_n: int = 3) -> List[Dict]:
    interesting = {
        "station",
        "confidence_bucket",
        "hours_to_peak_bucket",
        "peak_regime",
        "boundaryriskstatus",
        "nowcaststatus",
        "consensusstatus",
        "daystate",
        "runtime_quality_proxy",
        "uplift_bucket",
        "headroom_bucket",
    }
    rows = []
    for row in metric_rows:
        if row["scope"] != scope or row["segment"] not in interesting:
            continue
        if int(row["n"]) < min_n or row.get("bias") is None or row.get("overforecast_share") is None:
            continue
        rows.append(row)
    rows.sort(key=lambda item: (float(item["overforecast_share"]), abs(float(item["bias"])), item["n"]), reverse=True)
    return rows[:18]


def station_analysis(rows: Sequence[Dict]) -> List[Dict]:
    table = []
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row["icao"])].append(row)
    for icao, scoped in sorted(grouped.items()):
        metrics = extended_metrics(scoped)
        notes = []
        if metrics.get("n", 0) < 3:
            notes.append("sample thin")
        if metrics.get("bias") is not None and float(metrics["bias"]) <= -0.25:
            notes.append("systematic overforecast")
        if metrics.get("rmse") is not None and float(metrics["rmse"]) >= 0.75:
            notes.append("volatile")
        if icao == "LTAC":
            notes.append("keep stricter gating")
        table.append(
            {
                "station": icao,
                "n": metrics["n"],
                "bias": metrics["bias"],
                "mae": metrics["mae"],
                "rmse": metrics["rmse"],
                "contract_hit_rate": metrics["contract_hit_rate"],
                "overforecast_share": metrics["overforecast_share"],
                "station_correction_justified": bool(metrics.get("n", 0) >= 3 and metrics.get("bias") is not None and float(metrics["bias"]) <= -0.25),
                "notes": "; ".join(notes) if notes else "stable enough",
            }
        )
    table.sort(key=lambda item: abs(float(item["bias"])) if item.get("bias") is not None else 0.0, reverse=True)
    return table
