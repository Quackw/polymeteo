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
    CRITICAL_STATIONS,
    HIGH_CONFIDENCE_BUCKET,
    MID_CONFIDENCE_BUCKET,
    CalibrationProfile,
    build_bucket_rows,
    build_station_rows,
    build_walk_forward_splits,
    combined_metrics,
    enrich_station_day_rows,
    fit_calibration_profile,
    row_risk_score,
    select_signal_for_variant,
)


REPORT_PATH = Path("reports/analysis/polymeteo_floor_policy_only_replay.md")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_floor_policy_only_replay_summary.csv")
FAILURES_CSV_PATH = Path("reports/analysis/polymeteo_floor_policy_only_replay_failures.csv")

BASELINE_VARIANT = "baseline"
FLOOR_POLICY_ONLY_VARIANT = "floor_policy_only"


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


def baseline_row(row: Dict, station_thresholds: Dict[str, List[float]]) -> Dict:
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
    transformed["floor_override_triggered"] = False
    transformed["floor_policy_action"] = "baseline"
    return transformed


def apply_floor_policy_only_candidate(
    row: Dict,
    profile: CalibrationProfile,
    station_thresholds: Dict[str, List[float]],
) -> Dict:
    transformed = dict(row)
    adjusted = float(row["predictedmax"])
    risk_score = row_risk_score(row)
    penalty_applied = False
    if profile.overall_bias <= -0.20 and risk_score >= 2:
        penalty = min(0.45, 0.10 + abs(profile.overall_bias) * 0.50 + 0.05 * max(0, risk_score - 2))
        adjusted -= penalty
        penalty_applied = True

    floor = safe_float(row.get("observed_floor"))
    floor_override_triggered = False
    floor_action = "no_floor"
    if floor is not None and adjusted < floor:
        if row.get("peak_regime") == "past_peak_or_locked":
            floor_action = "late_day_floor_blocked"
        else:
            adjusted = floor
            floor_override_triggered = True
            floor_action = "pre_peak_floor_allowed"

    thresholds = station_thresholds.get(str(row.get("icao"))) or []
    transformed["variant"] = FLOOR_POLICY_ONLY_VARIANT
    transformed["predictedmax_adjusted"] = round(adjusted, 3)
    transformed["predicted_contract_adjusted"] = outcome_label_for_temp(transformed["predictedmax_adjusted"], thresholds)
    transformed["forecast_error"] = float(row["realmax"]) - float(transformed["predictedmax_adjusted"]) if row.get("realmax") is not None else None
    transformed["error"] = transformed["forecast_error"]
    transformed["contract_hit"] = (
        transformed["predicted_contract_adjusted"] == row.get("actual_contract")
        if row.get("actual_contract")
        else None
    )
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
    transformed["floor_override_triggered"] = floor_override_triggered
    transformed["floor_policy_action"] = floor_action
    transformed["penalty_applied"] = penalty_applied
    return transformed


def evaluate_floor_policy_only(rows: Sequence[Dict], station_thresholds: Dict[str, List[float]]) -> Dict[str, List[Dict]]:
    outputs = {BASELINE_VARIANT: [], FLOOR_POLICY_ONLY_VARIANT: []}
    for train_rows, eval_rows, eval_date in build_walk_forward_splits(rows):
        profile = fit_calibration_profile(train_rows)
        for row in eval_rows:
            base = baseline_row(row, station_thresholds)
            base["train_rows"] = profile.train_rows
            base["train_days"] = profile.train_days
            base["eval_date"] = eval_date
            outputs[BASELINE_VARIANT].append(base)

            variant = apply_floor_policy_only_candidate(row, profile, station_thresholds)
            variant["train_rows"] = profile.train_rows
            variant["train_days"] = profile.train_days
            variant["eval_date"] = eval_date
            outputs[FLOOR_POLICY_ONLY_VARIANT].append(variant)
    return outputs


def compare_rows(baseline_rows: Sequence[Dict], variant_rows: Sequence[Dict]) -> List[Dict]:
    lookup = {(row["icao"], row["localdate"]): row for row in baseline_rows}
    diffs: List[Dict] = []
    for row in variant_rows:
        key = (row["icao"], row["localdate"])
        base = lookup[key]
        base_abs = abs(float(base["forecast_error"]))
        variant_abs = abs(float(row["forecast_error"]))
        delta_abs = variant_abs - base_abs
        diffs.append(
            {
                "eval_date": row.get("eval_date"),
                "localdate": row.get("localdate"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "peak_regime": row.get("peak_regime"),
                "floor_policy_action": row.get("floor_policy_action"),
                "baseline_predictedmax": base.get("predictedmax_adjusted"),
                "variant_predictedmax": row.get("predictedmax_adjusted"),
                "observed_floor": row.get("observed_floor"),
                "realmax": row.get("realmax"),
                "baseline_abs_error": base_abs,
                "variant_abs_error": variant_abs,
                "delta_abs_error": delta_abs,
                "baseline_contract_hit": base.get("contract_hit"),
                "variant_contract_hit": row.get("contract_hit"),
                "confidence_bucket": row.get("confidence_bucket_adjusted"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "nowcast_status": row.get("nowcast_status"),
                "consensus_status": row.get("consensus_status"),
                "freshness_bucket": row.get("freshness_bucket"),
                "floor_override_triggered": row.get("floor_override_triggered"),
            }
        )
    return sorted(diffs, key=lambda item: (float(item["delta_abs_error"]), str(item["icao"])), reverse=True)


def build_fold_rows(variant_rows: Dict[str, List[Dict]]) -> List[Dict]:
    rows: List[Dict] = []
    for variant, scoped_rows in variant_rows.items():
        grouped: Dict[str, List[Dict]] = {}
        for row in scoped_rows:
            grouped.setdefault(str(row.get("eval_date")), []).append(row)
        for eval_date, fold_rows in sorted(grouped.items()):
            rows.append({"table": "fold", "variant": variant, "eval_date": eval_date, **combined_metrics(fold_rows)})
    return rows


def confidence_guard(rows: Sequence[Dict]) -> Optional[bool]:
    conf_lookup = {row["segment_value"]: row for row in build_bucket_rows(rows, "confidence_bucket_adjusted", "variant_confidence")}
    high = conf_lookup.get(HIGH_CONFIDENCE_BUCKET)
    mid = conf_lookup.get(MID_CONFIDENCE_BUCKET)
    if not high:
        return True
    if not mid or high.get("mae") is None or mid.get("mae") is None or high.get("contract_hit_rate") is None or mid.get("contract_hit_rate") is None:
        return False
    return float(high["mae"]) <= float(mid["mae"]) + 0.05 and float(high["contract_hit_rate"]) >= float(mid["contract_hit_rate"]) - 0.05


def critical_station_guard(baseline_rows: Sequence[Dict], variant_rows: Sequence[Dict]) -> tuple[bool, str]:
    base_stations = {row["segment_value"]: row for row in build_station_rows(baseline_rows, "variant_station")}
    var_stations = {row["segment_value"]: row for row in build_station_rows(variant_rows, "variant_station")}
    ok = True
    notes = []
    for station in CRITICAL_STATIONS:
        base = base_stations.get(station)
        var = var_stations.get(station)
        if not base or not var or base.get("mae") is None or var.get("mae") is None:
            continue
        mae_delta = float(var["mae"]) - float(base["mae"])
        hit_delta = None
        if base.get("contract_hit_rate") is not None and var.get("contract_hit_rate") is not None:
            hit_delta = float(var["contract_hit_rate"]) - float(base["contract_hit_rate"])
        notes.append(f"{station}:mae{mae_delta:+.2f}" + (f"/hit{hit_delta:+.2f}" if hit_delta is not None else ""))
        if mae_delta > 0.10:
            ok = False
        if hit_delta is not None and hit_delta < -0.10:
            ok = False
    return ok, ", ".join(notes)


def late_day_guard(baseline_rows: Sequence[Dict], variant_rows: Sequence[Dict]) -> tuple[Optional[bool], str]:
    base = [row for row in baseline_rows if row.get("peak_regime") == "past_peak_or_locked"]
    var = [row for row in variant_rows if row.get("peak_regime") == "past_peak_or_locked"]
    if not base or not var:
        return None, "no late-day rows"
    base_metrics = combined_metrics(base)
    var_metrics = combined_metrics(var)
    mae_ok = (
        base_metrics.get("mae") is not None
        and var_metrics.get("mae") is not None
        and float(var_metrics["mae"]) <= float(base_metrics["mae"]) + 0.10
    )
    hit_ok = (
        base_metrics.get("contract_hit_rate") is not None
        and var_metrics.get("contract_hit_rate") is not None
        and float(var_metrics["contract_hit_rate"]) >= float(base_metrics["contract_hit_rate"]) - 0.05
    )
    return bool(mae_ok and hit_ok), (
        f"late_day_mae {metric_or_blank(var_metrics.get('mae'))} vs {metric_or_blank(base_metrics.get('mae'))}, "
        f"hit {metric_or_blank(pct(var_metrics.get('contract_hit_rate')))} vs {metric_or_blank(pct(base_metrics.get('contract_hit_rate')))}"
    )


def floor_guard(row_diffs: Sequence[Dict]) -> tuple[Optional[bool], str]:
    triggered = [row for row in row_diffs if row.get("floor_override_triggered")]
    if not triggered:
        return True, "no triggered rows"
    worse_share = len([row for row in triggered if float(row["delta_abs_error"]) > 0]) / len(triggered)
    avg_delta = sum(float(row["delta_abs_error"]) for row in triggered) / len(triggered)
    passed = worse_share <= 0.50 and avg_delta <= 0.30
    return passed, f"triggered={len(triggered)}, worse_share={worse_share:.2f}, avg_delta={avg_delta:.2f}"


def fold_guard(fold_rows: Sequence[Dict]) -> tuple[Optional[bool], str]:
    baseline = {row["eval_date"]: row for row in fold_rows if row["variant"] == BASELINE_VARIANT}
    variant = {row["eval_date"]: row for row in fold_rows if row["variant"] == FLOOR_POLICY_ONLY_VARIANT}
    if not baseline or not variant:
        return None, "no folds"
    dates = sorted(set(baseline) & set(variant))
    non_worse = 0
    for date in dates:
        b_mae = baseline[date].get("mae")
        v_mae = variant[date].get("mae")
        if b_mae is not None and v_mae is not None and float(v_mae) <= float(b_mae) + 0.03:
            non_worse += 1
    share = non_worse / len(dates)
    return share >= 0.60, f"non_worse_folds={non_worse}/{len(dates)}"


def build_gate_summary(
    baseline_rows: Sequence[Dict],
    variant_rows: Sequence[Dict],
    row_diffs: Sequence[Dict],
    fold_rows: Sequence[Dict],
) -> Dict[str, object]:
    base = combined_metrics(baseline_rows)
    var = combined_metrics(variant_rows)

    bias_ok = None
    if base.get("bias") is not None and var.get("bias") is not None:
        bias_ok = abs(float(var["bias"])) < abs(float(base["bias"]))

    overforecast_ok = None
    if base.get("overforecast_share") is not None and var.get("overforecast_share") is not None:
        overforecast_ok = float(var["overforecast_share"]) < float(base["overforecast_share"])

    hit_ok = None
    if base.get("contract_hit_rate") is not None and var.get("contract_hit_rate") is not None:
        hit_ok = float(var["contract_hit_rate"]) >= float(base["contract_hit_rate"]) - 0.02

    underforecast_ok = None
    if base.get("underforecast_share") is not None and var.get("underforecast_share") is not None:
        underforecast_ok = float(var["underforecast_share"]) <= float(base["underforecast_share"]) + 0.10 and float(var["underforecast_share"]) <= 0.15

    conf_ok = confidence_guard(variant_rows)
    critical_ok, critical_notes = critical_station_guard(baseline_rows, variant_rows)
    late_ok, late_notes = late_day_guard(baseline_rows, variant_rows)
    floor_ok, floor_notes = floor_guard(row_diffs)
    slice_ok, slice_notes = fold_guard(fold_rows)

    reasons = []
    checks = [
        ("bias_not_improved", bias_ok),
        ("overforecast_not_improved", overforecast_ok),
        ("material_hit_rate_loss", hit_ok),
        ("underforecast_flip", underforecast_ok),
        ("high_confidence_miscalibration", conf_ok),
        ("critical_city_regression", critical_ok),
        ("late_day_or_floor_fragility", late_ok if late_ok is not None else False),
        ("floor_override_fragility", floor_ok if floor_ok is not None else False),
        ("narrow_slice_win", slice_ok if slice_ok is not None else False),
    ]
    accepted = True
    for reason, state in checks:
        if state is False:
            accepted = False
            reasons.append(reason)

    return {
        "table": "gate",
        "variant": FLOOR_POLICY_ONLY_VARIANT,
        "bias_improved": bias_ok,
        "overforecast_improved": overforecast_ok,
        "contract_hit_guard": hit_ok,
        "underforecast_guard": underforecast_ok,
        "high_confidence_guard": conf_ok,
        "critical_city_guard": critical_ok,
        "critical_city_notes": critical_notes,
        "late_day_guard": late_ok,
        "late_day_notes": late_notes,
        "floor_guard": floor_ok,
        "floor_notes": floor_notes,
        "slice_guard": slice_ok,
        "slice_notes": slice_notes,
        "accepted_candidate": accepted,
        "gate_reason": "ok" if accepted else ",".join(reasons),
    }


def build_overall_rows(evaluation_rows: Dict[str, List[Dict]]) -> List[Dict]:
    rows = []
    for variant, scoped_rows in evaluation_rows.items():
        rows.append({"table": "overall", "variant": variant, **combined_metrics(scoped_rows)})
    return rows


def render_report(overall_rows: Sequence[Dict], gate: Dict[str, object], row_diffs: Sequence[Dict]) -> str:
    baseline = next(row for row in overall_rows if row["variant"] == BASELINE_VARIANT)
    variant = next(row for row in overall_rows if row["variant"] == FLOOR_POLICY_ONLY_VARIANT)
    regressions = [row for row in row_diffs if float(row["delta_abs_error"]) > 0][:12]
    improvements = [row for row in row_diffs if float(row["delta_abs_error"]) < 0][:8]
    lines = [
        "# Floor-Policy-Only Walk-Forward Replay",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Fixed current state",
        "",
        "- `HOLD`",
        "- `baseline stays`",
        "- no runtime movement",
        "- no threshold movement",
        "- no staging movement",
        "- no soft promotion on partial improvement",
        "",
        "## Candidate under test",
        "",
        "- One hypothesis only: keep the anti-overforecast penalty path, but block observed-floor override in `past_peak_or_locked`.",
        "- No confidence change.",
        "- No signal-policy change.",
        "- No station correction.",
        "",
        "## Hard metrics vs baseline",
        "",
        render_table(
            ["Variant", "n", "MAE", "Bias", "RMSE", "Median |err|", "Hit-rate", "Overforecast", "Underforecast"],
            [
                [
                    row["variant"],
                    row["n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["rmse"]),
                    metric_or_blank(row["median_absolute_error"]),
                    metric_or_blank(pct(row["contract_hit_rate"])),
                    metric_or_blank(pct(row["overforecast_share"])),
                    metric_or_blank(pct(row["underforecast_share"])),
                ]
                for row in overall_rows
            ],
        ),
        "",
        f"- Bias delta vs baseline: **{metric_or_blank((variant['bias'] or 0.0) - (baseline['bias'] or 0.0))}°C**",
        f"- Overforecast delta vs baseline: **{metric_or_blank(pct((variant['overforecast_share'] or 0.0) - (baseline['overforecast_share'] or 0.0)))}**",
        f"- Contract hit-rate delta vs baseline: **{metric_or_blank(pct((variant['contract_hit_rate'] or 0.0) - (baseline['contract_hit_rate'] or 0.0)))}**",
        "",
        "## Hardened gate verdict",
        "",
        render_table(
            ["Check", "Result", "Notes"],
            [
                ["bias_improved", gate["bias_improved"], ""],
                ["overforecast_improved", gate["overforecast_improved"], ""],
                ["contract_hit_guard", gate["contract_hit_guard"], ""],
                ["underforecast_guard", gate["underforecast_guard"], ""],
                ["high_confidence_guard", gate["high_confidence_guard"], ""],
                ["critical_city_guard", gate["critical_city_guard"], gate["critical_city_notes"]],
                ["late_day_guard", gate["late_day_guard"], gate["late_day_notes"]],
                ["floor_guard", gate["floor_guard"], gate["floor_notes"]],
                ["slice_guard", gate["slice_guard"], gate["slice_notes"]],
                ["accepted_candidate", gate["accepted_candidate"], gate["gate_reason"]],
            ],
        ),
        "",
        "## Failure cases",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Floor action", "Base |err|", "Variant |err|", "Δ|err|"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    row["floor_policy_action"],
                    metric_or_blank(row["baseline_abs_error"]),
                    metric_or_blank(row["variant_abs_error"]),
                    metric_or_blank(row["delta_abs_error"]),
                ]
                for row in regressions
            ],
        ),
        "",
        "## Best row-level improvements",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Floor action", "Base |err|", "Variant |err|", "Δ|err|"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    row["floor_policy_action"],
                    metric_or_blank(row["baseline_abs_error"]),
                    metric_or_blank(row["variant_abs_error"]),
                    metric_or_blank(row["delta_abs_error"]),
                ]
                for row in improvements
            ],
        ),
        "",
        "## Verdict",
        "",
    ]
    if gate["accepted_candidate"]:
        lines.append("`PASS` -> следующий шаг может быть только tightly-scoped staging consideration.")
    else:
        lines.append("`FAIL` -> всё rollout-related остаётся blocked, baseline stays.")
    return "\n".join(lines) + "\n"


def run_floor_policy_only_replay(repo_root: Path) -> Dict[str, object]:
    _, station_day_rows, _ = build_intraday_temperature_rows(repo_root)
    peak_hours = load_station_peak_hours(repo_root)
    station_thresholds = load_station_thresholds(repo_root)
    station_day_rows = enrich_station_day_rows(station_day_rows, peak_hours)
    evaluation_rows = evaluate_floor_policy_only(station_day_rows, station_thresholds)
    overall_rows = build_overall_rows(evaluation_rows)
    fold_rows = build_fold_rows(evaluation_rows)
    row_diffs = compare_rows(evaluation_rows[BASELINE_VARIANT], evaluation_rows[FLOOR_POLICY_ONLY_VARIANT])
    gate = build_gate_summary(evaluation_rows[BASELINE_VARIANT], evaluation_rows[FLOOR_POLICY_ONLY_VARIANT], row_diffs, fold_rows)
    report = render_report(overall_rows, gate, row_diffs)
    return {
        "station_day_rows": station_day_rows,
        "evaluation_rows": evaluation_rows,
        "overall_rows": overall_rows,
        "fold_rows": fold_rows,
        "row_diffs": row_diffs,
        "gate": gate,
        "report": report,
    }


def main() -> None:
    result = run_floor_policy_only_replay(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(REPO_ROOT / SUMMARY_CSV_PATH, result["overall_rows"] + [result["gate"]] + result["fold_rows"])
    write_csv(REPO_ROOT / FAILURES_CSV_PATH, result["row_diffs"])
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {SUMMARY_CSV_PATH}")
    print(f"Wrote {FAILURES_CSV_PATH}")


if __name__ == "__main__":
    main()
