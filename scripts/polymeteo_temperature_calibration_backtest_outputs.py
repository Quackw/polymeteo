from __future__ import annotations

from datetime import datetime
from typing import Dict, Iterable, List, Optional, Sequence

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct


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


def build_rejected_interventions() -> List[str]:
    return [
        "Жёсткий глобальный downward shift отклонён: слишком тупой инструмент, который легко маскирует bias ценой локальных underforecast.",
        "Широкий grid search по penalties/caps отклонён: comparison set должен оставаться маленьким и понятным, иначе риск backtest overfitting слишком высок.",
        "Standalone shrinkage к current temp / floor отклонён как отдельный вариант: слишком fragile и поэтому оставлен только внутри combined_minimal.",
        "Отдельный station-only fix для EDDM отклонён на этой стадии: по станции пока слишком мало closeout observations для уверенного самостоятельного rule.",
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
    variant_comparison: Sequence[Dict],
    acceptance_rows: Sequence[Dict],
    rejected_interventions: Sequence[str],
    overforecast_rows: Sequence[Dict],
    comparison_set_size: int,
    walk_forward_evaluation_dates: int,
) -> str:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in analysis_metric_rows}
    overall = lookup.get(("station_day_temperature", "overall", "all")) or {}
    station_rows = [
        row for row in analysis_metric_rows
        if row["scope"] == "station_day_temperature" and row["segment"] == "station"
    ]
    station_rows.sort(key=lambda row: abs(float(row["bias"])) if row.get("bias") is not None else 0.0, reverse=True)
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
            f"- Comparison set size: **{comparison_set_size} variants**",
            f"- Walk-forward evaluation dates: **{walk_forward_evaluation_dates}**",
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
