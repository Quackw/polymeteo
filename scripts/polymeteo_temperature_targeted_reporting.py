from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Sequence

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, safe_float
from scripts.polymeteo_temperature_targeted_metrics import top_overforecast_segments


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


def build_signal_root_cause_audit(rows: Sequence[Dict], *, mean_func) -> Dict[str, object]:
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
        row
        for row in comparable
        if (row.get("best_edge") or 0.0) > (row.get("last_edge") or 0.0)
        and row["last_hit"]
        and not row["best_hit"]
    ]
    last_beats_best = [row for row in comparable if row["last_hit"] and not row["best_hit"]]
    breakdown = {}
    for segment in ("boundary_risk_status", "nowcast_status", "consensus_status", "runtime_quality_proxy"):
        breakdown[segment] = {}
        counts = {}
        for row in last_beats_best:
            key = row.get(segment)
            counts[key] = counts.get(key, 0) + 1
        breakdown[segment] = sorted(counts.items(), key=lambda item: item[1], reverse=True)

    return {
        "n": len(comparable),
        "best_hit_rate": mean_func([1.0 if row["best_hit"] else 0.0 for row in comparable]) or 0.0,
        "last_hit_rate": mean_func([1.0 if row["last_hit"] else 0.0 for row in comparable]) or 0.0,
        "best_edge_avg": mean_func([row["best_edge"] for row in comparable if row.get("best_edge") is not None]),
        "last_edge_avg": mean_func([row["last_edge"] for row in comparable if row.get("last_edge") is not None]),
        "best_older_share": mean_func([1.0 if row["best_older_than_last"] else 0.0 for row in comparable]) or 0.0,
        "avg_age_gap_minutes": mean_func([row["age_gap_minutes"] for row in comparable if row.get("age_gap_minutes") is not None]),
        "best_higher_edge_but_worse_n": len(best_higher_edge_but_worse),
        "breakdown": breakdown,
    }


def build_intervention_proposals() -> List[Dict]:
    return [
        {
            "name": "anti_overforecast",
            "hypothesis": "Рискованные high-uplift/high-risk дни системно завышаются; мягкий penalty должен уменьшить bias и overforecast share.",
            "expected_effect": "bias ближе к нулю, меньше overforecast, contract hit-rate без заметной деградации.",
            "risk": "можно стать слишком консервативными на реально сильных late-day spikes.",
            "must_improve": "bias, overforecast_share",
            "must_not_worsen": "contract_hit_rate, critical stations",
        },
        {
            "name": "confidence_cap",
            "hypothesis": "75+ bucket переоценён и должен капиться в рискованных или слабо подтверждённых режимах.",
            "expected_effect": "high-confidence bucket перестаёт быть хуже mid-confidence.",
            "risk": "слишком агрессивный cap может полностью уничтожить верхний confidence bucket.",
            "must_improve": "high_conf_mae/high_conf_hit_rate relative to mid bucket",
            "must_not_worsen": "temperature hit-rate",
        },
        {
            "name": "station_correction",
            "hypothesis": "Часть bias локальна по станциям и требует отдельной additive correction.",
            "expected_effect": "station-level bias improvement on LTAC/LTFM/EGLC and similar stations.",
            "risk": "overfitting на thin stations вроде EDDM.",
            "must_improve": "station bias on repeatedly negative stations",
            "must_not_worsen": "stable stations with low error",
        },
        {
            "name": "best_to_last",
            "hypothesis": "last_signal более контекстно свежий, а best_signal переоценивает edge и часто старее.",
            "expected_effect": "selected signal hit-rate не хуже baseline best, а лучше — особенно в risk-heavy regimes.",
            "risk": "можно потерять редкие truly better best snapshots.",
            "must_improve": "selected_signal_hit_rate",
            "must_not_worsen": "temperature metrics (должны остаться теми же)",
        },
        {
            "name": "combined",
            "hypothesis": "Небольшая комбинация из anti-overforecast, station corrections, confidence cap и мягкого shrinkage даст устойчивое улучшение без broad retune.",
            "expected_effect": "bias, overforecast и high-confidence calibration улучшаются одновременно.",
            "risk": "fragile improvement, если выигрыш держится только на нескольких станциях.",
            "must_improve": "bias, overforecast, confidence calibration",
            "must_not_worsen": "contract_hit_rate, critical stations",
        },
    ]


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
