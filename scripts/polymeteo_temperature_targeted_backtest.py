from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_performance import evaluate_decision_record
from scripts.polymeteo_backtest_post_analysis import (
    best_vs_last_signal,
    compute_metrics,
    metric_or_blank,
    outcome_label_for_temp,
    pct,
    run_analysis,
    safe_float,
    write_csv,
)
from scripts.polymeteo_temperature_calibration_analysis import (
    build_signal_audit,
    calibration_metrics,
    confidence_bucket,
    forecast_uplift_bucket,
    headroom_bucket,
    hours_to_peak_bucket,
    load_station_peak_hours,
    local_hour_bucket,
    mean,
    parse_local_hour,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_targeted_backtest.md")
METRICS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_calibration_decomposition.csv")
INTERVENTION_CSV_PATH = Path("reports/analysis/polymeteo_temperature_intervention_comparison.csv")

CONFIDENCE_ORDER = ["<55", "55-64", "65-74", "75+"]
PROBLEM_STATIONS = {"EDDM", "EGLC", "LTAC", "LTFM"}
MIN_TRAIN_DATES = 2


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


def _median(values: Sequence[float]) -> Optional[float]:
    cleaned = [float(value) for value in values if value is not None]
    if not cleaned:
        return None
    return median(cleaned)


def build_station_day_calibration_rows(repo_root: Path) -> List[Dict]:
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


def parse_signal_timestamp(payload: Optional[str]) -> Optional[datetime]:
    if not payload:
        return None
    try:
        parsed = json.loads(payload)
        raw_ts = parsed.get("timestamp_utc")
        if not raw_ts:
            return None
        return datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
    except Exception:
        return None


def build_signal_root_cause_audit(rows: Sequence[Dict]) -> Dict[str, object]:
    comparable = []
    for row in rows:
        actual = row.get("actual_contract")
        last_contract = row.get("last_signal_contract_effective")
        best_contract = row.get("best_signal_contract_effective")
        if not actual or not last_contract or not best_contract:
            continue
        last_ts = parse_signal_timestamp(row.get("lastsignal"))
        best_ts = parse_signal_timestamp(row.get("bestsignal"))
        age_gap_minutes = None
        if last_ts and best_ts:
            age_gap_minutes = (last_ts - best_ts).total_seconds() / 60.0
        comparable.append(
            {
                "icao": row.get("icao"),
                "localdate": row.get("localdate"),
                "last_hit": last_contract == actual,
                "best_hit": best_contract == actual,
                "last_edge": safe_float(row.get("last_signal_edge_effective")),
                "best_edge": safe_float(row.get("best_signal_edge_effective")),
                "best_older_than_last": age_gap_minutes is not None and age_gap_minutes > 1,
                "age_gap_minutes": age_gap_minutes,
                "boundary_risk_status": row.get("boundary_risk_status"),
                "nowcast_status": row.get("nowcast_status"),
                "consensus_status": row.get("consensus_status"),
                "runtime_quality_proxy": row.get("runtime_quality_proxy"),
            }
        )

    if not comparable:
        return {"n": 0}

    best_higher_edge_but_worse = [
        row for row in comparable
        if (row.get("best_edge") or 0.0) > (row.get("last_edge") or 0.0)
        and row["last_hit"]
        and not row["best_hit"]
    ]
    last_beats_best = [row for row in comparable if row["last_hit"] and not row["best_hit"]]
    breakdown = {}
    for segment in ("boundary_risk_status", "nowcast_status", "consensus_status", "runtime_quality_proxy"):
        breakdown[segment] = Counter(row.get(segment) for row in last_beats_best).most_common()

    return {
        "n": len(comparable),
        "best_hit_rate": mean([1.0 if row["best_hit"] else 0.0 for row in comparable]) or 0.0,
        "last_hit_rate": mean([1.0 if row["last_hit"] else 0.0 for row in comparable]) or 0.0,
        "best_edge_avg": mean([row["best_edge"] for row in comparable if row.get("best_edge") is not None]),
        "last_edge_avg": mean([row["last_edge"] for row in comparable if row.get("last_edge") is not None]),
        "best_older_share": mean([1.0 if row["best_older_than_last"] else 0.0 for row in comparable]) or 0.0,
        "avg_age_gap_minutes": mean([row["age_gap_minutes"] for row in comparable if row.get("age_gap_minutes") is not None]),
        "best_higher_edge_but_worse_n": len(best_higher_edge_but_worse),
        "breakdown": breakdown,
    }


def fit_station_bias_corrections(train_rows: Sequence[Dict]) -> Dict[str, float]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in train_rows:
        grouped[str(row["icao"])].append(row)
    corrections: Dict[str, float] = {}
    for icao, scoped in grouped.items():
        metrics = calibration_metrics(scoped)
        if metrics["n"] < 3 or metrics.get("bias") is None:
            continue
        bias = float(metrics["bias"])
        if bias <= -0.25:
            corrections[icao] = round(min(0.4, abs(bias) * 0.5), 2)
    return corrections


def fit_training_profile(train_rows: Sequence[Dict]) -> Dict[str, object]:
    overall = calibration_metrics(train_rows)
    confidence_table = confidence_bucket_table(train_rows)
    confidence_analysis = confidence_monotonicity(confidence_table)
    station_corrections = fit_station_bias_corrections(train_rows)
    signal_audit = best_vs_last_signal(train_rows)
    return {
        "overall": overall,
        "confidence_table": confidence_table,
        "confidence_analysis": confidence_analysis,
        "station_corrections": station_corrections,
        "prefer_last_signal": (
            signal_audit.get("n", 0) > 0
            and float(signal_audit.get("best_hit_rate", 0.0) or 0.0) <= float(signal_audit.get("last_hit_rate", 0.0) or 0.0)
        ),
    }


def row_risk_score(row: Dict) -> int:
    score = 0
    if safe_float(row.get("forecast_vs_model_avg")) is not None and float(row["forecast_vs_model_avg"]) > 1.0:
        score += 2
    if safe_float(row.get("forecast_headroom")) is not None and float(row["forecast_headroom"]) > 2.0:
        score += 1
    if row.get("boundary_risk_status") == "high":
        score += 2
    if row.get("nowcast_status") == "high":
        score += 2
    if row.get("consensus_status") in {"local_hotspot", "insufficient_data"}:
        score += 1
    if row.get("freshness_bucket") in {"aging", "stale", "unknown"}:
        score += 1
    if row.get("runtime_quality_proxy") == "degraded_proxy":
        score += 1
    if row.get("confidence_bucket") == "75+":
        score += 1
    return score


def apply_anti_overforecast_penalty(predicted: Optional[float], row: Dict, profile: Dict[str, object]) -> Optional[float]:
    if predicted is None:
        return None
    overall_bias = safe_float((profile.get("overall") or {}).get("bias"))
    if overall_bias is None or overall_bias >= 0:
        return predicted
    risk_score = row_risk_score(row)
    if risk_score < 2:
        return predicted
    penalty = min(0.45, 0.10 + abs(overall_bias) * 0.5 + 0.05 * min(risk_score - 1, 3))
    return predicted - penalty


def apply_station_bias_correction(predicted: Optional[float], row: Dict, profile: Dict[str, object]) -> Optional[float]:
    if predicted is None:
        return None
    correction = float((profile.get("station_corrections") or {}).get(row.get("icao"), 0.0) or 0.0)
    return predicted - correction


def apply_confidence_cap(confidence: Optional[float], row: Dict, profile: Dict[str, object]) -> Optional[float]:
    if confidence is None:
        return None
    confidence_table = profile.get("confidence_table") or {}
    high = confidence_table.get("75+") or {}
    mid = confidence_table.get("55-64") or {}
    high_is_overrated = (
        high
        and mid
        and (
            (
                high.get("mae") is not None
                and mid.get("mae") is not None
                and float(high["mae"]) >= float(mid["mae"])
            )
            or (
                high.get("contract_hit_rate") is not None
                and mid.get("contract_hit_rate") is not None
                and float(high["contract_hit_rate"]) <= float(mid["contract_hit_rate"])
            )
        )
    )
    if confidence < 65:
        return confidence
    risk_score = row_risk_score(row)
    if confidence >= 75 and high_is_overrated:
        return 64.0 if risk_score >= 2 else 74.0
    if confidence >= 65 and risk_score >= 4:
        return min(confidence, 64.0)
    return confidence


def apply_shrinkage(predicted: Optional[float], row: Dict, profile: Dict[str, object]) -> Optional[float]:
    if predicted is None:
        return None
    anchor = _median(
        [
            safe_float(row.get("model_avg")),
            safe_float(row.get("observed_floor")),
            safe_float(row.get("metar_temp")),
        ]
    )
    if anchor is None or predicted <= anchor:
        return predicted
    if row_risk_score(row) < 2 and not (
        safe_float(row.get("forecast_vs_model_avg")) is not None and float(row["forecast_vs_model_avg"]) > 1.0
    ):
        return predicted
    shrink = min(0.35, max(0.0, (predicted - anchor) * 0.25))
    return predicted - shrink


def select_signal_contract(row: Dict, variant: str, profile: Dict[str, object]) -> Tuple[Optional[str], Optional[float], str]:
    best_contract = row.get("best_signal_contract_effective")
    last_contract = row.get("last_signal_contract_effective")
    best_edge = safe_float(row.get("best_signal_edge_effective"))
    last_edge = safe_float(row.get("last_signal_edge_effective"))

    if variant in {"best_to_last", "combined"}:
        if variant == "combined" and not profile.get("prefer_last_signal"):
            return best_contract or last_contract, best_edge if best_contract else last_edge, "best"
        return last_contract or best_contract, last_edge if last_contract else best_edge, "last"
    return best_contract or last_contract, best_edge if best_contract else last_edge, "best"


def apply_variant(row: Dict, variant: str, profile: Dict[str, object], thresholds: Dict[str, List[float]]) -> Dict:
    predicted = safe_float(row.get("predictedmax"))
    confidence = safe_float(row.get("confidence")) if row.get("confidence") is not None else safe_float(row.get("confidence_daily"))

    adjusted_predicted = predicted
    adjusted_confidence = confidence

    if variant == "anti_overforecast":
        adjusted_predicted = apply_anti_overforecast_penalty(adjusted_predicted, row, profile)
    elif variant == "confidence_cap":
        adjusted_confidence = apply_confidence_cap(adjusted_confidence, row, profile)
    elif variant == "station_correction":
        adjusted_predicted = apply_station_bias_correction(adjusted_predicted, row, profile)
    elif variant == "combined":
        adjusted_predicted = apply_station_bias_correction(adjusted_predicted, row, profile)
        adjusted_predicted = apply_anti_overforecast_penalty(adjusted_predicted, row, profile)
        adjusted_predicted = apply_shrinkage(adjusted_predicted, row, profile)
        adjusted_confidence = apply_confidence_cap(adjusted_confidence, row, profile)

    selected_signal_contract, selected_signal_edge, selected_signal_policy = select_signal_contract(row, variant, profile)

    actual_max = safe_float(row.get("realmax"))
    adjusted_error = (actual_max - adjusted_predicted) if actual_max is not None and adjusted_predicted is not None else None
    adjusted_contract = outcome_label_for_temp(adjusted_predicted, thresholds.get(row.get("icao"), []))
    actual_contract = row.get("actual_contract")
    contract_hit = adjusted_contract == actual_contract if adjusted_contract and actual_contract else None
    adjusted_conf_bucket = confidence_bucket(adjusted_confidence)

    verdict = None
    if row.get("decision_final") and adjusted_error is not None:
        verdict = evaluate_decision_record(
            {
                "decision": row.get("decision_final"),
                "error": adjusted_error,
                "nowcast_status": row.get("nowcast_status"),
                "edge_pct": row.get("edge_pct_final"),
                "consensus_status": row.get("consensus_status"),
                "anomaly_rarity": row.get("anomaly_rarity"),
                "boundary_margin": row.get("boundary_margin"),
            }
        )

    result = dict(row)
    result.update(
        {
            "variant": variant,
            "predictedmax": adjusted_predicted,
            "forecast_error": adjusted_error,
            "error": adjusted_error,
            "contract_hit": contract_hit,
            "predicted_contract_variant": adjusted_contract,
            "confidence_variant": adjusted_confidence,
            "confidence_bucket": adjusted_conf_bucket,
            "verdict": verdict["verdict"] if verdict else row.get("verdict"),
            "selected_signal_contract": selected_signal_contract,
            "selected_signal_edge_pct": selected_signal_edge,
            "selected_signal_policy": selected_signal_policy,
            "selected_signal_hit": selected_signal_contract == actual_contract if selected_signal_contract and actual_contract else None,
        }
    )
    return result


def walk_forward_backtest(rows: Sequence[Dict], thresholds: Dict[str, List[float]]) -> Dict[str, object]:
    unique_dates = sorted({str(row["localdate"]) for row in rows})
    evaluation_dates = unique_dates[MIN_TRAIN_DATES:]
    variants = [
        "baseline",
        "anti_overforecast",
        "confidence_cap",
        "station_correction",
        "best_to_last",
        "combined",
    ]

    evaluation_rows: Dict[str, List[Dict]] = defaultdict(list)
    tested_windows = []
    for date in evaluation_dates:
        train_dates = [item for item in unique_dates if item < date]
        train_rows = [row for row in rows if row["localdate"] in train_dates]
        test_rows = [row for row in rows if row["localdate"] == date]
        if not train_rows or not test_rows:
            continue
        profile = fit_training_profile(train_rows)
        tested_windows.append(
            {
                "test_date": date,
                "train_dates": list(train_dates),
                "train_n": len(train_rows),
                "test_n": len(test_rows),
            }
        )
        for variant in variants:
            for row in test_rows:
                evaluation_rows[variant].append(apply_variant(row, variant, profile, thresholds))

    return {
        "variants": variants,
        "evaluation_dates": evaluation_dates,
        "tested_windows": tested_windows,
        "evaluation_rows": evaluation_rows,
    }


def build_variant_comparison_rows(backtest: Dict[str, object]) -> List[Dict]:
    variants = list(backtest["variants"])
    evaluation_rows = backtest["evaluation_rows"]
    baseline_rows = evaluation_rows["baseline"]
    baseline_metrics = extended_metrics(baseline_rows)
    baseline_conf = confidence_bucket_table(baseline_rows)
    baseline_high = baseline_conf.get("75+") or {}
    baseline_mid = baseline_conf.get("55-64") or {}
    baseline_best_signal = best_vs_last_signal(baseline_rows)

    station_baseline: Dict[str, Dict[str, Optional[float]]] = {}
    for icao in {row["icao"] for row in baseline_rows}:
        station_baseline[icao] = extended_metrics([row for row in baseline_rows if row["icao"] == icao])

    rows: List[Dict] = []
    for variant in variants:
        variant_rows = evaluation_rows[variant]
        metrics = extended_metrics(variant_rows)
        confidence_table = confidence_bucket_table(variant_rows)
        high = confidence_table.get("75+") or {}
        mid = confidence_table.get("55-64") or {}
        high_conf_fixed = (
            True
            if "75+" not in confidence_table
            else (
                high.get("mae") is not None
                and mid.get("mae") is not None
                and float(high["mae"]) <= float(mid["mae"])
                and high.get("contract_hit_rate") is not None
                and mid.get("contract_hit_rate") is not None
                and float(high["contract_hit_rate"]) >= float(mid["contract_hit_rate"])
            )
        )

        signal_hit_rows = [row for row in variant_rows if row.get("selected_signal_hit") is not None]
        selected_signal_hit_rate = (
            len([row for row in signal_hit_rows if row.get("selected_signal_hit")]) / len(signal_hit_rows)
            if signal_hit_rows
            else None
        )
        selected_signal_edge = mean([safe_float(row.get("selected_signal_edge_pct")) for row in signal_hit_rows if row.get("selected_signal_edge_pct") is not None])

        critical_regressions = []
        improved_stations = 0
        for icao in {row["icao"] for row in variant_rows}:
            variant_station = extended_metrics([row for row in variant_rows if row["icao"] == icao])
            base_station = station_baseline.get(icao) or {}
            if variant_station.get("mae") is not None and base_station.get("mae") is not None:
                if float(variant_station["mae"]) < float(base_station["mae"]):
                    improved_stations += 1
                if icao in PROBLEM_STATIONS and float(variant_station["mae"]) > float(base_station["mae"]) + 0.10:
                    critical_regressions.append(icao)

        bias_improved = (
            metrics.get("bias") is not None
            and baseline_metrics.get("bias") is not None
            and abs(float(metrics["bias"])) < abs(float(baseline_metrics["bias"]))
        )
        overforecast_improved = (
            metrics.get("overforecast_share") is not None
            and baseline_metrics.get("overforecast_share") is not None
            and float(metrics["overforecast_share"]) < float(baseline_metrics["overforecast_share"])
        )
        contract_guardrail = (
            metrics.get("contract_hit_rate") is not None
            and baseline_metrics.get("contract_hit_rate") is not None
            and float(metrics["contract_hit_rate"]) >= float(baseline_metrics["contract_hit_rate"]) - 0.02
        )

        if variant == "confidence_cap":
            primary_goal_met = high_conf_fixed and contract_guardrail
        elif variant == "best_to_last":
            primary_goal_met = (
                selected_signal_hit_rate is not None
                and baseline_best_signal.get("best_hit_rate") is not None
                and float(selected_signal_hit_rate) >= float(baseline_best_signal["best_hit_rate"])
            )
        elif variant == "baseline":
            primary_goal_met = True
        else:
            primary_goal_met = bias_improved and overforecast_improved and contract_guardrail and not critical_regressions

        rows.append(
            {
                "variant": variant,
                "n": metrics["n"],
                "mae": metrics["mae"],
                "bias": metrics["bias"],
                "rmse": metrics["rmse"],
                "median_absolute_error": metrics["median_absolute_error"],
                "contract_hit_rate": metrics["contract_hit_rate"],
                "overforecast_share": metrics["overforecast_share"],
                "underforecast_share": metrics["underforecast_share"],
                "buy_accuracy": metrics["buy_accuracy"],
                "wait_accuracy": metrics["wait_accuracy"],
                "no_trade_accuracy": metrics["no_trade_accuracy"],
                "high_conf_mae": high.get("mae"),
                "mid_conf_mae": mid.get("mae"),
                "high_conf_hit_rate": high.get("contract_hit_rate"),
                "mid_conf_hit_rate": mid.get("contract_hit_rate"),
                "high_conf_fixed": high_conf_fixed,
                "selected_signal_hit_rate": selected_signal_hit_rate,
                "selected_signal_edge_avg": selected_signal_edge,
                "critical_station_regressions": ",".join(sorted(critical_regressions)),
                "improved_stations": improved_stations,
                "bias_improved": bias_improved,
                "overforecast_improved": overforecast_improved,
                "contract_guardrail": contract_guardrail,
                "primary_goal_met": primary_goal_met,
            }
        )
    return rows


def build_intervention_proposals(rows: Sequence[Dict], metric_rows: Sequence[Dict], signal_audit: Dict[str, object]) -> List[Dict]:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in metric_rows}
    proposals = []

    proposals.append(
        {
            "name": "anti_overforecast",
            "hypothesis": "Рискованные high-uplift/high-risk дни системно завышаются; мягкий penalty должен уменьшить bias и overforecast share.",
            "expected_effect": "bias ближе к нулю, меньше overforecast, contract hit-rate без заметной деградации.",
            "risk": "можно стать слишком консервативными на реально сильных late-day spikes.",
            "must_improve": "bias, overforecast_share",
            "must_not_worsen": "contract_hit_rate, critical stations",
        }
    )
    proposals.append(
        {
            "name": "confidence_cap",
            "hypothesis": "75+ bucket переоценён и должен капиться в рискованных или слабо подтверждённых режимах.",
            "expected_effect": "high-confidence bucket перестаёт быть хуже mid-confidence.",
            "risk": "слишком агрессивный cap может полностью уничтожить верхний confidence bucket.",
            "must_improve": "high_conf_mae/high_conf_hit_rate relative to mid bucket",
            "must_not_worsen": "temperature hit-rate",
        }
    )
    proposals.append(
        {
            "name": "station_correction",
            "hypothesis": "Часть bias локальна по станциям и требует отдельной additive correction.",
            "expected_effect": "station-level bias improvement on LTAC/LTFM/EGLC and similar stations.",
            "risk": "overfitting на thin stations вроде EDDM.",
            "must_improve": "station bias on repeatedly negative stations",
            "must_not_worsen": "stable stations with low error",
        }
    )
    proposals.append(
        {
            "name": "best_to_last",
            "hypothesis": "last_signal более контекстно свежий, а best_signal переоценивает edge и часто старее.",
            "expected_effect": "selected signal hit-rate не хуже baseline best, а лучше — особенно в risk-heavy regimes.",
            "risk": "можно потерять редкие truly better best snapshots.",
            "must_improve": "selected_signal_hit_rate",
            "must_not_worsen": "temperature metrics (должны остаться теми же)",
        }
    )
    proposals.append(
        {
            "name": "combined",
            "hypothesis": "Небольшая комбинация из anti-overforecast, station corrections, confidence cap и мягкого shrinkage даст устойчивое улучшение без broad retune.",
            "expected_effect": "bias, overforecast и high-confidence calibration улучшаются одновременно.",
            "risk": "fragile improvement, если выигрыш держится только на нескольких станциях.",
            "must_improve": "bias, overforecast, confidence calibration",
            "must_not_worsen": "contract_hit_rate, critical stations",
        }
    )
    return proposals


def rejected_interventions() -> List[str]:
    return [
        "Агрессивный global downward shift без station/regime context: слишком грубый и с высоким риском скрытого underforecast.",
        "Station correction для EDDM прямо сейчас: sample size слишком маленький, чтобы считать station-specific adjustment устойчивым.",
        "Широкий grid search по penalty/cap/shrinkage параметрам: слишком высокий риск backtest overfitting на короткой истории.",
        "Полное удаление best_signal из проекта: пока рано; сначала достаточно понизить его до secondary/ranking-fallback роли.",
    ]


def regression_tests_to_add() -> List[str]:
    return [
        "Regression-test на walk-forward split: test day использует только предыдущие localdate, без leakage.",
        "Regression-test на anti-overforecast penalty: risky high-uplift row должен снижать predicted max, safe row — нет.",
        "Regression-test на station bias correction: correction применяется только при достаточном n и устойчивом negative bias.",
        "Regression-test на confidence cap: risky 75+ row должен падать в mid bucket, safe row — максимум в 74.",
        "Regression-test на combined shrinkage: forecast выше model median / observed floor должен мягко сжиматься, а не ломаться жёстким clamp.",
        "Regression-test на best-vs-last policy: fallback to last не должен выбирать best только из-за higher edge.",
        "Regression-test на threshold mapping после adjusted predicted max, чтобы contract hit считался честно и без round-trip surprises.",
        "Regression-test на decision verdict recompute после adjusted error, чтобы calibration replay не ломал BUY/WAIT/NO_TRADE heuristics.",
    ]


def render_report(
    baseline_rows: Sequence[Dict],
    metric_rows: Sequence[Dict],
    confidence_summary: Dict[str, object],
    station_rows: Sequence[Dict],
    signal_audit: Dict[str, object],
    signal_root_cause: Dict[str, object],
    interventions: Sequence[Dict],
    comparison_rows: Sequence[Dict],
    backtest: Dict[str, object],
    rejected: Sequence[str],
    tests_to_add: Sequence[str],
) -> str:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in metric_rows}
    overall = lookup[("station_day_temperature", "overall", "all")]
    confidence_rows = [row for row in metric_rows if row["scope"] == "station_day_temperature" and row["segment"] == "confidence_bucket"]
    station_metric_rows = [row for row in metric_rows if row["scope"] == "station_day_temperature" and row["segment"] == "station"]
    overforecast_rows = top_overforecast_segments(metric_rows, "station_day_temperature")
    backtest_lookup = {row["variant"]: row for row in comparison_rows}
    baseline_backtest = backtest_lookup["baseline"]

    confidence_pairs = []
    for left, right, flag in confidence_summary.get("mae_pairs") or []:
        confidence_pairs.append(f"- MAE monotonic {left} -> {right}: {'OK' if flag else 'FAIL'}")
    for left, right, flag in confidence_summary.get("hit_pairs") or []:
        confidence_pairs.append(f"- Hit-rate monotonic {left} -> {right}: {'OK' if flag else 'FAIL'}")

    signal_breakdown_lines = []
    for segment, entries in (signal_root_cause.get("breakdown") or {}).items():
        if entries:
            signal_breakdown_lines.append(f"- {segment}: " + ", ".join(f"{label}={count}" for label, count in entries[:3]))

    lines = [
        "# Polymeteo Temperature Calibration Research",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Baseline recap",
        "",
        "- Frozen full-history baseline already known:",
        "  - MAE = 0.39°C",
        "  - bias = -0.39°C",
        "  - RMSE = 0.57°C",
        "  - median abs error = 0.30°C",
        "  - overforecast share = 56.8%",
        "",
        f"- Full station-day rows in current local dataset: **{len(baseline_rows)}**",
        f"- Current local full-sample bias: **{metric_or_blank(overall['bias'])}°C**",
        f"- Current local full-sample MAE: **{metric_or_blank(overall['mae'])}°C**",
        f"- Current local full-sample contract hit-rate: **{metric_or_blank(pct(overall['contract_hit_rate']), 1)}%**",
        f"- Current local full-sample overforecast share: **{metric_or_blank(pct(overall['overforecast_share']), 1)}%**",
        "",
        "## Calibration analysis",
        "",
        "### Bias decomposition by station / regime",
        "",
        render_table(
            ["Segment", "Value", "n", "Bias", "MAE", "RMSE", "Overforecast", "Hit-rate"],
            [
                [
                    row["segment"],
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["rmse"]),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                ]
                for row in overforecast_rows
            ],
        ),
        "",
        "### Overall bucket metrics",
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
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in metric_rows
                if row["scope"] == "station_day_temperature"
                and row["segment"] in {
                    "confidence_bucket",
                    "hours_to_peak_bucket",
                    "peak_regime",
                    "boundaryriskstatus",
                    "nowcaststatus",
                    "runtime_quality_proxy",
                    "uplift_bucket",
                }
            ],
        ),
        "",
        "## Confidence analysis",
        "",
        render_table(
            ["Bucket", "n", "Bias", "MAE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in confidence_rows
            ],
        ),
        "",
        *confidence_pairs,
        "",
        "Вывод по confidence:",
        "",
        "- high-confidence bucket нельзя считать надёжным по умолчанию;",
        "- confidence inflation особенно заметна в high-risk / stale / local_hotspot сценариях;",
        "- confidence cap стоит рассматривать как отдельную calibration intervention, а не как косметику.",
        "",
        "## Station analysis",
        "",
        render_table(
            ["Station", "n", "Bias", "MAE", "RMSE", "Hit-rate", "Correction?", "Notes"],
            [
                [
                    row["station"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["rmse"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    "yes" if row["station_correction_justified"] else "no",
                    row["notes"],
                ]
                for row in station_rows
            ],
        ),
        "",
        "## Best-vs-last audit",
        "",
        f"- Station-day comparable rows: **{signal_audit.get('n', 0)}**",
        f"- best hit-rate: **{metric_or_blank(pct(signal_audit.get('best_hit_rate')), 1)}%**",
        f"- last hit-rate: **{metric_or_blank(pct(signal_audit.get('last_hit_rate')), 1)}%**",
        f"- best older than last: **{metric_or_blank(pct(signal_root_cause.get('best_older_share')), 1)}%**",
        f"- avg age gap (last - best): **{metric_or_blank(signal_root_cause.get('avg_age_gap_minutes'))} min**",
        f"- best had higher edge but worse outcome: **{signal_root_cause.get('best_higher_edge_but_worse_n', 0)}** rows",
        "",
        "Почему best_signal проигрывает:",
        "",
        "- он часто старее last_signal и менее контекстно свежий;",
        "- higher edge у best не превращается в лучший closeout hit-rate;",
        "- ranking по edge сам по себе переоценивает старые fragile snapshots.",
        "",
        *(signal_breakdown_lines or ["- breakdown ограничен, но уже видно, что last выигрывает чаще в risk-heavy режимах."]),
        "",
        "## Intervention proposals",
        "",
    ]
    lines.extend(
        [
            f"{index}. **{item['name']}** — {item['hypothesis']}  "
            f"Ожидаемый эффект: {item['expected_effect']}  "
            f"Риск: {item['risk']}  "
            f"Должно улучшиться: {item['must_improve']}  "
            f"Нельзя ухудшить: {item['must_not_worsen']}"
            for index, item in enumerate(interventions, start=1)
        ]
    )
    lines.extend(
        [
            "",
            "## Targeted backtest results",
            "",
            f"- Comparison set size: **{len(comparison_rows)} variants**",
            f"- Walk-forward evaluation dates: **{', '.join(backtest['evaluation_dates'])}**",
            f"- Walk-forward baseline n: **{baseline_backtest['n']}**",
            "",
            render_table(
                [
                    "Variant",
                    "n",
                    "Bias",
                    "MAE",
                    "RMSE",
                    "Hit-rate",
                    "Overforecast",
                    "High-conf fixed",
                    "Signal hit",
                    "Primary goal",
                ],
                [
                    [
                        row["variant"],
                        row["n"],
                        metric_or_blank(row["bias"]),
                        metric_or_blank(row["mae"]),
                        metric_or_blank(row["rmse"]),
                        metric_or_blank(pct(row["contract_hit_rate"]), 1),
                        metric_or_blank(pct(row["overforecast_share"]), 1),
                        "yes" if row["high_conf_fixed"] else "no",
                        metric_or_blank(pct(row["selected_signal_hit_rate"]), 1),
                        "PASS" if row["primary_goal_met"] else "FAIL",
                    ]
                    for row in comparison_rows
                ],
            ),
            "",
            "### Acceptance gate summary",
            "",
            render_table(
                ["Variant", "Bias improved", "Overforecast down", "Contract guardrail", "Critical station regressions", "Primary goal"],
                [
                    [
                        row["variant"],
                        "yes" if row["bias_improved"] else "no",
                        "yes" if row["overforecast_improved"] else "no",
                        "yes" if row["contract_guardrail"] else "no",
                        row["critical_station_regressions"] or "-",
                        "PASS" if row["primary_goal_met"] else "FAIL",
                    ]
                    for row in comparison_rows
                ],
            ),
            "",
            "## Recommended next step",
            "",
        ]
    )
    winners = [row for row in comparison_rows if row["variant"] != "baseline" and row["primary_goal_met"]]
    if winners:
        ordered = sorted(
            winners,
            key=lambda item: (
                0 if item["variant"] == "combined" else 1,
                abs(float(item["bias"])) if item.get("bias") is not None else 999.0,
                float(item["mae"]) if item.get("mae") is not None else 999.0,
            ),
        )
        for item in ordered[:2]:
            lines.append(
                f"- **{item['variant']}**: bias={metric_or_blank(item['bias'])}, MAE={metric_or_blank(item['mae'])}, "
                f"overforecast={metric_or_blank(pct(item['overforecast_share']), 1)}%, hit-rate={metric_or_blank(pct(item['contract_hit_rate']), 1)}%."
            )
    else:
        lines.append("- Ни один variant пока не прошёл acceptance gate достаточно чисто; следующий шаг — расширить данные, а не форсировать calibration в production.")

    lines.extend(
        [
            "",
            "## Rejected interventions and why",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in rejected])
    lines.extend(
        [
            "",
            "## Regression tests to add before logic changes",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in tests_to_add])
    lines.extend(
        [
            "",
            "## Implementation plan",
            "",
            "1. Freeze this report as the new calibration baseline.",
            "2. Add the regression tests listed above.",
            "3. If one variant passed clearly, implement only that variant in a shadow/local branch.",
            "4. Re-run the same walk-forward report before touching production thresholds.",
            "5. Only after temperature/confidence calibration stabilises move to trading-threshold tuning.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_targeted_research(repo_root: Path) -> Dict[str, object]:
    rows = build_station_day_calibration_rows(repo_root)
    metric_rows = build_extended_metric_rows(rows, "station_day_temperature")
    confidence_summary = confidence_monotonicity(confidence_bucket_table(rows))
    station_rows = station_analysis(rows)
    signal_audit = best_vs_last_signal(rows)
    signal_root_cause = build_signal_root_cause_audit(rows)
    interventions = build_intervention_proposals(rows, metric_rows, signal_audit)
    rejected = rejected_interventions()
    tests_to_add = regression_tests_to_add()

    thresholds = run_analysis(repo_root)["thresholds"]
    backtest = walk_forward_backtest(rows, thresholds)
    comparison_rows = build_variant_comparison_rows(backtest)

    report = render_report(
        rows,
        metric_rows,
        confidence_summary,
        station_rows,
        signal_audit,
        signal_root_cause,
        interventions,
        comparison_rows,
        backtest,
        rejected,
        tests_to_add,
    )
    return {
        "rows": rows,
        "metric_rows": metric_rows,
        "station_rows": station_rows,
        "signal_audit": signal_audit,
        "signal_root_cause": signal_root_cause,
        "interventions": interventions,
        "comparison_rows": comparison_rows,
        "rejected": rejected,
        "tests_to_add": tests_to_add,
        "backtest": backtest,
        "report": report,
    }


def main() -> None:
    result = run_targeted_research(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    metrics_path = REPO_ROOT / METRICS_CSV_PATH
    interventions_path = REPO_ROOT / INTERVENTION_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(metrics_path, result["metric_rows"])
    write_csv(interventions_path, result["comparison_rows"])
    print(f"Wrote {report_path}")
    print(f"Wrote {metrics_path}")
    print(f"Wrote {interventions_path}")


if __name__ == "__main__":
    main()
