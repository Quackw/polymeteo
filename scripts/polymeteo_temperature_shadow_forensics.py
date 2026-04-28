from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import (
    load_station_thresholds,
    metric_or_blank,
    outcome_label_for_temp,
    safe_float,
    write_csv,
)
from scripts.polymeteo_temperature_calibration_analysis import (
    build_intraday_temperature_rows,
    load_station_peak_hours,
)
from scripts.polymeteo_temperature_calibration_backtest import (
    apply_confidence_variant,
    build_walk_forward_splits,
    combined_metrics,
    enrich_station_day_rows,
    fit_calibration_profile,
    format_percent,
    row_risk_score,
    select_signal_for_variant,
    selected_signal_metrics,
)
from scripts.polymeteo_temperature_shadow_replay import (
    BASELINE_VARIANT,
    SHADOW_VARIANT,
    run_shadow_replay,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_shadow_forensics.md")
CASES_CSV_PATH = Path("reports/analysis/polymeteo_temperature_shadow_forensics_cases.csv")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_temperature_shadow_forensics_summary.csv")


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


def floor_override_triggered(baseline_row: Dict, shadow_row: Dict) -> bool:
    floor = safe_float(shadow_row.get("observed_floor"))
    base_pred = safe_float(baseline_row.get("predictedmax_adjusted"))
    shadow_pred = safe_float(shadow_row.get("predictedmax_adjusted"))
    if floor is None or base_pred is None or shadow_pred is None:
        return False
    return abs(shadow_pred - floor) < 1e-9 and floor > base_pred


def build_row_diffs(baseline_rows: Sequence[Dict], shadow_rows: Sequence[Dict]) -> List[Dict]:
    baseline_lookup = {(row["icao"], row["localdate"]): row for row in baseline_rows}
    diffs: List[Dict] = []
    for shadow_row in shadow_rows:
        key = (shadow_row["icao"], shadow_row["localdate"])
        baseline_row = baseline_lookup[key]
        base_abs = abs(float(baseline_row["forecast_error"]))
        shadow_abs = abs(float(shadow_row["forecast_error"]))
        floor_override = floor_override_triggered(baseline_row, shadow_row)
        diffs.append(
            {
                "table": "row_diff",
                "eval_date": shadow_row.get("eval_date"),
                "icao": shadow_row.get("icao"),
                "city": shadow_row.get("city"),
                "realmax": shadow_row.get("realmax"),
                "baseline_predictedmax": baseline_row.get("predictedmax_adjusted"),
                "shadow_predictedmax": shadow_row.get("predictedmax_adjusted"),
                "observed_floor": shadow_row.get("observed_floor"),
                "baseline_error": baseline_row.get("forecast_error"),
                "shadow_error": shadow_row.get("forecast_error"),
                "baseline_abs_error": base_abs,
                "shadow_abs_error": shadow_abs,
                "delta_abs_error": shadow_abs - base_abs,
                "baseline_contract_hit": baseline_row.get("contract_hit"),
                "shadow_contract_hit": shadow_row.get("contract_hit"),
                "baseline_confidence_bucket": baseline_row.get("confidence_bucket_adjusted"),
                "shadow_confidence_bucket": shadow_row.get("confidence_bucket_adjusted"),
                "floor_override_triggered": floor_override,
                "prediction_increased": safe_float(shadow_row.get("predictedmax_adjusted")) > safe_float(baseline_row.get("predictedmax_adjusted")),
                "boundary_risk_status": shadow_row.get("boundary_risk_status"),
                "nowcast_status": shadow_row.get("nowcast_status"),
                "consensus_status": shadow_row.get("consensus_status"),
                "freshness_bucket": shadow_row.get("freshness_bucket"),
                "peak_regime": shadow_row.get("peak_regime"),
                "forecast_vs_model_avg": shadow_row.get("forecast_vs_model_avg"),
                "forecast_headroom": shadow_row.get("forecast_headroom"),
                "selected_signal_base": baseline_row.get("selected_signal_contract"),
                "selected_signal_shadow": shadow_row.get("selected_signal_contract"),
                "selected_signal_hit_base": baseline_row.get("selected_signal_hit"),
                "selected_signal_hit_shadow": shadow_row.get("selected_signal_hit"),
            }
        )
    diffs.sort(key=lambda row: (row["eval_date"], -float(row["delta_abs_error"]), str(row["icao"])))
    return diffs


def select_focus_dates(row_diffs: Sequence[Dict], top_n: int = 2) -> List[str]:
    totals: Dict[str, Dict[str, float]] = {}
    for row in row_diffs:
        bucket = totals.setdefault(str(row["eval_date"]), {"n": 0, "delta": 0.0})
        bucket["n"] += 1
        bucket["delta"] += float(row["delta_abs_error"])
    ranked = sorted(
        totals.items(),
        key=lambda item: (item[1]["delta"] / item[1]["n"], item[1]["n"]),
        reverse=True,
    )
    return [date for date, _ in ranked[:top_n]]


def build_cause_summary(row_diffs: Sequence[Dict], focus_dates: Sequence[str]) -> List[Dict]:
    def summarize(label: str, scoped_rows: Sequence[Dict]) -> Dict:
        n = len(scoped_rows)
        return {
            "table": "cause_summary",
            "cause": label,
            "n": n,
            "avg_delta_abs_error": sum(float(row["delta_abs_error"]) for row in scoped_rows) / n if n else None,
            "worse_n": len([row for row in scoped_rows if float(row["delta_abs_error"]) > 0]),
            "improve_n": len([row for row in scoped_rows if float(row["delta_abs_error"]) < 0]),
        }

    focus_rows = [row for row in row_diffs if row["eval_date"] in set(focus_dates)]
    floor_rows = [row for row in row_diffs if row["floor_override_triggered"]]
    no_floor_rows = [row for row in row_diffs if not row["floor_override_triggered"]]
    return [
        summarize("focus_dates", focus_rows),
        summarize("floor_override_triggered", floor_rows),
        summarize("no_floor_override", no_floor_rows),
        summarize(
            "focus_dates_floor_override",
            [row for row in focus_rows if row["floor_override_triggered"]],
        ),
        summarize(
            "focus_dates_no_floor_override",
            [row for row in focus_rows if not row["floor_override_triggered"]],
        ),
    ]


def build_focus_pattern_rows(row_diffs: Sequence[Dict], focus_dates: Sequence[str]) -> List[Dict]:
    grouped: Dict[Tuple[str, str, str, str, str, bool], List[Dict]] = {}
    for row in row_diffs:
        if row["eval_date"] not in set(focus_dates):
            continue
        key = (
            str(row.get("boundary_risk_status")),
            str(row.get("nowcast_status")),
            str(row.get("consensus_status")),
            str(row.get("freshness_bucket")),
            str(row.get("peak_regime")),
            bool(row.get("floor_override_triggered")),
        )
        grouped.setdefault(key, []).append(row)
    rows: List[Dict] = []
    for key, scoped_rows in grouped.items():
        rows.append(
            {
                "table": "focus_pattern",
                "boundary_risk_status": key[0],
                "nowcast_status": key[1],
                "consensus_status": key[2],
                "freshness_bucket": key[3],
                "peak_regime": key[4],
                "floor_override_triggered": key[5],
                "n": len(scoped_rows),
                "avg_delta_abs_error": sum(float(row["delta_abs_error"]) for row in scoped_rows) / len(scoped_rows),
                "worse_n": len([row for row in scoped_rows if float(row["delta_abs_error"]) > 0]),
            }
        )
    rows.sort(key=lambda row: row["avg_delta_abs_error"], reverse=True)
    return rows


def run_no_floor_counterfactual(repo_root: Path, station_day_rows: Sequence[Dict]) -> Dict[str, object]:
    thresholds = load_station_thresholds(repo_root)
    rows: List[Dict] = []
    for train_rows, eval_rows, eval_date in build_walk_forward_splits(station_day_rows):
        profile = fit_calibration_profile(train_rows)
        for row in eval_rows:
            adjusted = float(row["predictedmax"])
            risk = row_risk_score(row)
            if profile.overall_bias <= -0.20 and risk >= 2:
                penalty = min(0.45, 0.10 + abs(profile.overall_bias) * 0.50 + 0.05 * max(0, risk - 2))
                adjusted -= penalty
            confidence_adjusted, confidence_bucket_adjusted = apply_confidence_variant(row, "confidence_cap", profile)
            selected_contract, selected_edge, selected_source = select_signal_for_variant(row, "best_to_last")
            transformed = dict(row)
            transformed["predictedmax_adjusted"] = round(adjusted, 3)
            transformed["predicted_contract_adjusted"] = outcome_label_for_temp(transformed["predictedmax_adjusted"], thresholds.get(row["icao"]) or [])
            transformed["forecast_error"] = float(row["realmax"]) - float(transformed["predictedmax_adjusted"])
            transformed["error"] = transformed["forecast_error"]
            transformed["contract_hit"] = transformed["predicted_contract_adjusted"] == row.get("actual_contract") if row.get("actual_contract") else None
            transformed["confidence_adjusted"] = confidence_adjusted
            transformed["confidence_bucket_adjusted"] = confidence_bucket_adjusted
            transformed["confidence_bucket"] = confidence_bucket_adjusted
            transformed["selected_signal_contract"] = selected_contract
            transformed["selected_signal_edge_pct"] = selected_edge
            transformed["selected_signal_source"] = selected_source
            transformed["selected_signal_hit"] = selected_contract == row.get("actual_contract") if selected_contract and row.get("actual_contract") else None
            transformed["eval_date"] = eval_date
            rows.append(transformed)
    return {
        "rows": rows,
        "metrics": combined_metrics(rows),
        "signal_metrics": selected_signal_metrics(rows),
    }


def render_report(
    focus_dates: Sequence[str],
    cause_summary_rows: Sequence[Dict],
    top_case_rows: Sequence[Dict],
    focus_pattern_rows: Sequence[Dict],
    counterfactual: Dict[str, object],
) -> str:
    counter_metrics = counterfactual["metrics"]
    counter_signal = counterfactual["signal_metrics"]
    lines = [
        "# Shadow Replay Forensics",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Focus Dates",
        "",
        f"- Worst shadow-replay fold dates by average delta abs error: **{', '.join(focus_dates)}**",
        "",
        "## Root Cause Summary",
        "",
        render_table(
            ["Cause", "n", "Avg delta abs error", "Worse n", "Improve n"],
            [[
                row["cause"],
                row["n"],
                metric_or_blank(row["avg_delta_abs_error"]),
                row["worse_n"],
                row["improve_n"],
            ] for row in cause_summary_rows],
        ),
        "",
        "Ключевой сигнал: `floor_override_triggered` даёт практически всю тяжёлую деградацию. Когда shadow bundle не попадает в floor override, средняя delta abs error почти не меняется.",
        "",
        "## Worst Row-Level Cases",
        "",
        render_table(
            ["Date", "ICAO", "Base pred", "Shadow pred", "Floor", "Base err", "Shadow err", "Δ|err|", "Floor override"],
            [[
                row["eval_date"],
                row["icao"],
                row["baseline_predictedmax"],
                row["shadow_predictedmax"],
                row["observed_floor"],
                metric_or_blank(row["baseline_error"]),
                metric_or_blank(row["shadow_error"]),
                metric_or_blank(row["delta_abs_error"]),
                row["floor_override_triggered"],
            ] for row in top_case_rows],
        ),
        "",
        "## Focus-Date Pattern Breakdown",
        "",
        render_table(
            ["Boundary", "Nowcast", "Consensus", "Freshness", "Peak regime", "Floor override", "n", "Avg Δ|err|"],
            [[
                row["boundary_risk_status"],
                row["nowcast_status"],
                row["consensus_status"],
                row["freshness_bucket"],
                row["peak_regime"],
                row["floor_override_triggered"],
                row["n"],
                metric_or_blank(row["avg_delta_abs_error"]),
            ] for row in focus_pattern_rows[:10]],
        ),
        "",
        "## Diagnostic Counterfactual: Same Bundle Without Floor Override",
        "",
        render_table(
            ["Metric", "Value"],
            [
                ["MAE", metric_or_blank(counter_metrics.get("mae"))],
                ["Bias", metric_or_blank(counter_metrics.get("bias"))],
                ["RMSE", metric_or_blank(counter_metrics.get("rmse"))],
                ["Contract hit-rate", format_percent(counter_metrics.get("contract_hit_rate"))],
                ["Overforecast", format_percent(counter_metrics.get("overforecast_share"))],
                ["Underforecast", format_percent(counter_metrics.get("underforecast_share"))],
                ["Selected signal hit-rate", format_percent(counter_signal.get("selected_signal_hit_rate"))],
            ],
        ),
        "",
        "Этот counterfactual нужен только как forensic sanity check. Он показывает, что floor override действительно главный источник провала текущего shadow bundle. Но его полное отключение тоже нельзя принимать вслепую: bias переворачивается в underforecast.",
        "",
        "## Conclusion",
        "",
        "1. Основной провал shadow bundle рождается не в confidence cap и не в last-signal policy, а в `observed_floor` override на поздних peak-locked днях.",
        "2. Следующая безопасная гипотеза должна тестировать именно floor logic отдельно: не убирать его глобально, а проверять conditional floor policy только там, где baseline forecast действительно должен быть ниже допустимого физического минимума, а не просто ниже позднего observed floor.",
    ]
    return "\n".join(lines) + "\n"


def run_forensics(repo_root: Path) -> Dict[str, object]:
    replay = run_shadow_replay(repo_root)
    baseline_rows = replay["evaluation_rows"][BASELINE_VARIANT]
    shadow_rows = replay["evaluation_rows"][SHADOW_VARIANT]
    row_diffs = build_row_diffs(baseline_rows, shadow_rows)
    focus_dates = select_focus_dates(row_diffs, top_n=2)
    cause_summary_rows = build_cause_summary(row_diffs, focus_dates)
    focus_pattern_rows = build_focus_pattern_rows(row_diffs, focus_dates)
    top_case_rows = sorted(
        [row for row in row_diffs if row["eval_date"] in set(focus_dates)],
        key=lambda row: float(row["delta_abs_error"]),
        reverse=True,
    )[:12]

    _, station_day_rows, _ = build_intraday_temperature_rows(repo_root)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(repo_root))
    counterfactual = run_no_floor_counterfactual(repo_root, station_day_rows)
    report = render_report(
        focus_dates=focus_dates,
        cause_summary_rows=cause_summary_rows,
        top_case_rows=top_case_rows,
        focus_pattern_rows=focus_pattern_rows,
        counterfactual=counterfactual,
    )
    summary_rows = cause_summary_rows + focus_pattern_rows[:20]
    summary_rows.append({"table": "counterfactual_overall", **counterfactual["metrics"]})
    summary_rows.append({"table": "counterfactual_signal", **counterfactual["signal_metrics"]})
    return {
        "row_diffs": row_diffs,
        "focus_dates": focus_dates,
        "cause_summary_rows": cause_summary_rows,
        "focus_pattern_rows": focus_pattern_rows,
        "counterfactual": counterfactual,
        "summary_rows": summary_rows,
        "report": report,
    }


def main() -> None:
    result = run_forensics(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    cases_path = REPO_ROOT / CASES_CSV_PATH
    summary_path = REPO_ROOT / SUMMARY_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(cases_path, result["row_diffs"])
    write_csv(summary_path, result["summary_rows"])
    print(f"Wrote {report_path}")
    print(f"Wrote {cases_path}")
    print(f"Wrote {summary_path}")


if __name__ == "__main__":
    main()
