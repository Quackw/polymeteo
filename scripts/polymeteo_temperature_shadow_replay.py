from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import (
    load_station_thresholds,
    metric_or_blank,
    outcome_label_for_temp,
    pct,
    safe_float,
    write_csv,
)
from scripts.polymeteo_temperature_calibration_analysis import (
    build_intraday_temperature_rows,
    load_station_peak_hours,
)
from scripts.polymeteo_temperature_calibration_backtest import (
    CalibrationProfile,
    apply_confidence_variant,
    apply_temperature_variant,
    build_acceptance_gate,
    build_bucket_rows,
    build_station_rows,
    build_walk_forward_splits,
    combined_metrics,
    enrich_station_day_rows,
    fit_calibration_profile,
    format_percent,
    selected_signal_metrics,
    select_signal_for_variant,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_shadow_replay.md")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_temperature_shadow_replay_summary.csv")
FOLDS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_shadow_replay_folds.csv")

BASELINE_VARIANT = "baseline"
SHADOW_VARIANT = "shadow_candidate_bundle"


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


def transform_shadow_row(row: Dict, profile: CalibrationProfile, station_thresholds: Dict[str, List[float]]) -> Dict:
    transformed = dict(row)
    adjusted_max = apply_temperature_variant(row, "anti_overforecast_penalty", profile)
    thresholds = station_thresholds.get(str(row.get("icao"))) or []
    adjusted_contract = outcome_label_for_temp(adjusted_max, thresholds)
    adjusted_confidence, adjusted_bucket = apply_confidence_variant(row, "confidence_cap", profile)
    selected_contract, selected_edge, selected_source = select_signal_for_variant(row, "best_to_last")
    transformed["variant"] = SHADOW_VARIANT
    transformed["predictedmax_adjusted"] = adjusted_max
    transformed["predicted_contract_adjusted"] = adjusted_contract
    transformed["forecast_error"] = (float(row["realmax"]) - adjusted_max) if row.get("realmax") is not None else None
    transformed["error"] = transformed["forecast_error"]
    transformed["contract_hit"] = adjusted_contract == row.get("actual_contract") if row.get("actual_contract") else None
    transformed["confidence_adjusted"] = adjusted_confidence
    transformed["confidence_bucket_adjusted"] = adjusted_bucket
    transformed["confidence_bucket"] = adjusted_bucket
    transformed["selected_signal_contract"] = selected_contract
    transformed["selected_signal_edge_pct"] = selected_edge
    transformed["selected_signal_source"] = selected_source
    transformed["selected_signal_hit"] = (
        selected_contract == row.get("actual_contract")
        if selected_contract and row.get("actual_contract")
        else None
    )
    return transformed


def transform_baseline_row(row: Dict, station_thresholds: Dict[str, List[float]]) -> Dict:
    transformed = dict(row)
    transformed["variant"] = BASELINE_VARIANT
    transformed["predictedmax_adjusted"] = safe_float(row.get("predictedmax"))
    transformed["predicted_contract_adjusted"] = row.get("predicted_contract_actual_schema") or row.get("predicted_contract")
    transformed["forecast_error"] = row.get("forecast_error")
    transformed["error"] = row.get("forecast_error")
    transformed["contract_hit"] = row.get("contract_hit")
    transformed["confidence_adjusted"] = safe_float(row.get("confidence"))
    transformed["confidence_bucket_adjusted"] = row.get("confidence_bucket")
    transformed["confidence_bucket"] = row.get("confidence_bucket")
    selected_contract, selected_edge, selected_source = select_signal_for_variant(row, "baseline")
    transformed["selected_signal_contract"] = selected_contract
    transformed["selected_signal_edge_pct"] = selected_edge
    transformed["selected_signal_source"] = selected_source
    transformed["selected_signal_hit"] = (
        selected_contract == row.get("actual_contract")
        if selected_contract and row.get("actual_contract")
        else None
    )
    return transformed


def evaluate_shadow_bundle(rows: Sequence[Dict], station_thresholds: Dict[str, List[float]]) -> Dict[str, List[Dict]]:
    outputs = {BASELINE_VARIANT: [], SHADOW_VARIANT: []}
    for train_rows, eval_rows, eval_date in build_walk_forward_splits(rows):
        profile = fit_calibration_profile(train_rows)
        for row in eval_rows:
            baseline_row = transform_baseline_row(row, station_thresholds)
            baseline_row["train_rows"] = profile.train_rows
            baseline_row["train_days"] = profile.train_days
            baseline_row["eval_date"] = eval_date
            outputs[BASELINE_VARIANT].append(baseline_row)

            shadow_row = transform_shadow_row(row, profile, station_thresholds)
            shadow_row["train_rows"] = profile.train_rows
            shadow_row["train_days"] = profile.train_days
            shadow_row["eval_date"] = eval_date
            outputs[SHADOW_VARIANT].append(shadow_row)
    return outputs


def build_overall_row(variant: str, rows: Sequence[Dict], baseline_signal_hit_rate: Optional[float]) -> Dict:
    metrics = combined_metrics(rows)
    signal_metrics = selected_signal_metrics(rows)
    conf_lookup = {row["segment_value"]: row for row in build_bucket_rows(rows, "confidence_bucket_adjusted", "shadow_confidence")}
    high = conf_lookup.get("75+")
    mid = conf_lookup.get("55-64")
    if not high:
        high_conf_status = "75+ capped away"
    elif high.get("mae") is not None and mid and mid.get("mae") is not None:
        high_conf_status = "75+ <= 55-64" if float(high["mae"]) <= float(mid["mae"]) else "75+ worse than 55-64"
    else:
        high_conf_status = "insufficient"
    return {
        "table": "overall",
        "variant": variant,
        **metrics,
        **signal_metrics,
        "selected_signal_hit_rate_delta_vs_best": (
            None
            if baseline_signal_hit_rate is None or signal_metrics.get("selected_signal_hit_rate") is None
            else float(signal_metrics["selected_signal_hit_rate"]) - float(baseline_signal_hit_rate)
        ),
        "high_confidence_status": high_conf_status,
    }


def build_fold_rows(variant_rows: Dict[str, List[Dict]]) -> List[Dict]:
    rows: List[Dict] = []
    for variant, scoped_rows in variant_rows.items():
        grouped: Dict[str, List[Dict]] = {}
        for row in scoped_rows:
            grouped.setdefault(str(row.get("eval_date")), []).append(row)
        for eval_date, fold_rows in sorted(grouped.items()):
            rows.append(
                {
                    "table": "fold",
                    "variant": variant,
                    "eval_date": eval_date,
                    **combined_metrics(fold_rows),
                    **selected_signal_metrics(fold_rows),
                }
            )
    return rows


def render_report(
    evaluation_rows: Dict[str, List[Dict]],
    overall_rows: Sequence[Dict],
    fold_rows: Sequence[Dict],
    acceptance_gate: Dict[str, object],
) -> str:
    baseline = next(row for row in overall_rows if row["variant"] == BASELINE_VARIANT)
    shadow = next(row for row in overall_rows if row["variant"] == SHADOW_VARIANT)
    station_rows = build_station_rows(evaluation_rows[SHADOW_VARIANT], "shadow_station")
    station_rows.sort(key=lambda row: abs(float(row["bias"])) if row.get("bias") is not None else 0.0, reverse=True)
    confidence_rows = build_bucket_rows(evaluation_rows[SHADOW_VARIANT], "confidence_bucket_adjusted", "shadow_confidence")
    fold_table = [
        [
            row["variant"],
            row["eval_date"],
            row["n"],
            metric_or_blank(row["mae"]),
            metric_or_blank(row["bias"]),
            format_percent(row["contract_hit_rate"]),
            format_percent(row["overforecast_share"]),
        ]
        for row in fold_rows
    ]
    lines = [
        "# Temperature Calibration Shadow Replay",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Bundle Under Test",
        "",
        "- temperature path: `anti_overforecast_penalty`",
        "- confidence path: `confidence_cap`",
        "- signal policy: `best_to_last`",
        "- intentionally excluded: station-specific correction, anchor shrinkage, trading-threshold changes",
        "",
        "## Overall Result",
        "",
        render_table(
            ["Variant", "n", "MAE", "Bias", "RMSE", "Hit-rate", "Overforecast", "High-conf", "Selected signal hit"],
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
                for row in overall_rows
            ],
        ),
        "",
        f"- Bias delta vs baseline: **{metric_or_blank((shadow['bias'] or 0.0) - (baseline['bias'] or 0.0))}°C**",
        f"- Overforecast delta vs baseline: **{format_percent((shadow['overforecast_share'] or 0.0) - (baseline['overforecast_share'] or 0.0))}%**",
        f"- Contract hit-rate delta vs baseline: **{format_percent((shadow['contract_hit_rate'] or 0.0) - (baseline['contract_hit_rate'] or 0.0))}%**",
        f"- Selected signal hit-rate delta vs baseline-best: **{format_percent(shadow['selected_signal_hit_rate_delta_vs_best'])}%**",
        "",
        "## Acceptance Gate",
        "",
        render_table(
            ["Variant", "Bias", "Overforecast", "Hit guard", "Confidence", "Critical stations", "Signal", "Accepted", "Reason"],
            [[
                acceptance_gate["variant"],
                acceptance_gate["bias_improved"],
                acceptance_gate["overforecast_reduced"],
                acceptance_gate["contract_hit_guard"],
                acceptance_gate["confidence_guard"],
                acceptance_gate["critical_station_guard"],
                acceptance_gate["signal_guard"],
                acceptance_gate["accepted_candidate"],
                acceptance_gate["gate_reason"],
            ]],
        ),
        "",
        "## Confidence Buckets For Shadow Bundle",
        "",
        render_table(
            ["Bucket", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            [[
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                format_percent(row["contract_hit_rate"]),
                format_percent(row["overforecast_share"]),
            ] for row in confidence_rows],
        ),
        "",
        "## Critical Station Snapshot",
        "",
        render_table(
            ["Station", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            [[
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                format_percent(row["contract_hit_rate"]),
                format_percent(row["overforecast_share"]),
            ] for row in station_rows if row["segment_value"] in {"EDDM", "EGLC", "LTAC", "LTFM"}],
        ),
        "",
        "## Fold-by-Fold Replay",
        "",
        render_table(
            ["Variant", "Date", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            fold_table,
        ),
        "",
        "## Recommendation",
        "",
    ]
    if acceptance_gate.get("accepted_candidate"):
        lines.append("1. Этот bundle можно считать лучшим кандидатом на следующий shadow stage без изменения trading thresholds.")
        lines.append("2. Перед любым runtime-экспериментом оставить station corrections и shrinkage выключенными и проверить тот же bundle на следующем накопленном блоке дней.")
    else:
        lines.append("1. Этот bundle пока не переводить в runtime: он не проходит acceptance gate на текущем локальном replay.")
        lines.append("2. Следующим шагом не расширять bundle, а накопить ещё closeout-дней и повторить ровно тот же shadow replay без новых параметров.")
    return "\n".join(lines) + "\n"


def run_shadow_replay(repo_root: Path) -> Dict[str, object]:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(repo_root)
    peak_hours = load_station_peak_hours(repo_root)
    station_thresholds = load_station_thresholds(repo_root)
    station_day_rows = enrich_station_day_rows(station_day_rows, peak_hours)
    evaluation_rows = evaluate_shadow_bundle(station_day_rows, station_thresholds)
    baseline_signal = selected_signal_metrics(evaluation_rows[BASELINE_VARIANT]).get("selected_signal_hit_rate")
    overall_rows = [
        build_overall_row(BASELINE_VARIANT, evaluation_rows[BASELINE_VARIANT], baseline_signal),
        build_overall_row(SHADOW_VARIANT, evaluation_rows[SHADOW_VARIANT], baseline_signal),
    ]
    acceptance_gate = build_acceptance_gate(
        variant=SHADOW_VARIANT,
        baseline_metrics=combined_metrics(evaluation_rows[BASELINE_VARIANT]),
        variant_metrics=combined_metrics(evaluation_rows[SHADOW_VARIANT]),
        baseline_rows=evaluation_rows[BASELINE_VARIANT],
        variant_rows=evaluation_rows[SHADOW_VARIANT],
    )
    fold_rows = build_fold_rows(evaluation_rows)
    report = render_report(evaluation_rows, overall_rows, fold_rows, acceptance_gate)
    return {
        "intraday_rows": intraday_rows,
        "station_day_rows": station_day_rows,
        "evaluation_rows": evaluation_rows,
        "overall_rows": overall_rows,
        "fold_rows": fold_rows,
        "acceptance_gate": acceptance_gate,
        "report": report,
    }


def main() -> None:
    result = run_shadow_replay(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    summary_path = REPO_ROOT / SUMMARY_CSV_PATH
    folds_path = REPO_ROOT / FOLDS_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(summary_path, result["overall_rows"] + [{"table": "acceptance_gate", **result["acceptance_gate"]}])
    write_csv(folds_path, result["fold_rows"])
    print(f"Wrote {report_path}")
    print(f"Wrote {summary_path}")
    print(f"Wrote {folds_path}")


if __name__ == "__main__":
    main()
