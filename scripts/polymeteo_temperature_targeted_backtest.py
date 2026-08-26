from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_performance import evaluate_decision_record
from scripts.polymeteo_backtest_post_analysis import (
    best_vs_last_signal,
    metric_or_blank,
    outcome_label_for_temp,
    pct,
    run_analysis,
    safe_float,
    write_csv,
)
from scripts.polymeteo_temperature_calibration_analysis import (
    calibration_metrics,
    confidence_bucket,
    mean,
)
from scripts.polymeteo_temperature_targeted_reporting import (
    build_intervention_proposals,
    build_signal_root_cause_audit as build_signal_root_cause_report,
    parse_signal_timestamp,
    regression_tests_to_add,
    rejected_interventions,
    render_report,
    render_table,
)
from scripts.polymeteo_temperature_targeted_metrics import (
    _median,
    build_extended_metric_rows,
    build_station_day_calibration_rows,
    confidence_bucket_table,
    confidence_monotonicity,
    extended_metrics,
    station_analysis,
    top_overforecast_segments,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_targeted_backtest.md")
METRICS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_calibration_decomposition.csv")
INTERVENTION_CSV_PATH = Path("reports/analysis/polymeteo_temperature_intervention_comparison.csv")

PROBLEM_STATIONS = {"EDDM", "EGLC", "LTAC", "LTFM"}
MIN_TRAIN_DATES = 2


def build_signal_root_cause_audit(rows: Sequence[Dict]) -> Dict[str, object]:
    return build_signal_root_cause_report(rows, mean_func=mean)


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


def run_targeted_research(repo_root: Path) -> Dict[str, object]:
    rows = build_station_day_calibration_rows(repo_root)
    metric_rows = build_extended_metric_rows(rows, "station_day_temperature")
    confidence_summary = confidence_monotonicity(confidence_bucket_table(rows))
    station_rows = station_analysis(rows)
    signal_audit = best_vs_last_signal(rows)
    signal_root_cause = build_signal_root_cause_audit(rows)
    interventions = build_intervention_proposals()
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
