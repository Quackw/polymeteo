from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct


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


def build_ci_rows(rows: Sequence[Dict]) -> List[Dict]:
    result: List[Dict] = []
    for row in rows:
        for metric, point_key, low_key, high_key, width_key, pct_mode in (
            ("mae", "mae", "mae_ci_low", "mae_ci_high", "mae_ci_width", False),
            ("bias", "bias", "bias_ci_low", "bias_ci_high", "bias_ci_width", False),
            ("contract_hit_rate", "contract_hit_rate", "hit_rate_ci_low", "hit_rate_ci_high", "hit_rate_ci_width", True),
            ("overforecast_share", "overforecast_share", "overforecast_ci_low", "overforecast_ci_high", "overforecast_ci_width", True),
        ):
            point_estimate = row.get(point_key)
            ci_low = row.get(low_key)
            ci_high = row.get(high_key)
            result.append(
                {
                    "city": row["city"],
                    "icao": row["icao"],
                    "metric": metric,
                    "sample_size": row["station_day_n"],
                    "point_estimate": pct(point_estimate) if pct_mode else point_estimate,
                    "ci_low": pct(ci_low) if pct_mode and ci_low is not None else ci_low,
                    "ci_high": pct(ci_high) if pct_mode and ci_high is not None else ci_high,
                    "ci_width": pct(row.get(width_key)) if pct_mode and row.get(width_key) is not None else row.get(width_key),
                    "uncertainty_note": "approximate 95% Wilson bound" if pct_mode else "approximate 95% bootstrap bound",
                    "sample_note": row["sample_note"],
                    "statistical_reliability": row["statistical_reliability"],
                }
            )
    return result


def build_report(
    rows: Sequence[Dict],
    *,
    report_path: Path,
    summary_csv_path: Path,
    ci_csv_path: Path,
    generated_at: Optional[datetime] = None,
) -> str:
    best = rows[:5]
    worst = sorted(rows, key=lambda row: row["overall_robustness_rank"], reverse=True)[:5]
    fragile = [
        row
        for row in rows
        if (
            int(row.get("quality_rank") or 99) <= 5
            or (
                row.get("contract_hit_rate") is not None
                and float(row["contract_hit_rate"]) >= 0.80
                and row.get("mae") is not None
                and float(row["mae"]) <= 0.25
            )
        )
        and (
            row.get("trust_level") != "high"
            or row.get("promotion_eligibility") != "ready now"
            or row.get("raw_vs_robust_conflict")
        )
    ]
    ready = [row for row in rows if row["promotion_eligibility"] == "ready now"]
    need_history = [row for row in rows if row["promotion_eligibility"] == "need more history"]
    hold = [row for row in rows if row["promotion_eligibility"] == "hold"]
    gated = [row for row in rows if row["promotion_eligibility"] == "separate gate required"]
    low_stats = [row for row in rows if row["statistical_reliability"] == "low"]
    high_stats = [row for row in rows if row["statistical_reliability"] == "high"]
    hidden_instability = [row for row in rows if row["raw_vs_robust_conflict"] or row["regime_change_warning"]]

    executive_lines = [
        f"- Сейчас в decision-grade таблице **{len(rows)}** городов, но только **{len([row for row in rows if row['trust_level'] == 'high'])}** имеют `high trust`.",
        f"- Статистически устойчивых (`high statistical reliability`) городов сейчас: **{', '.join(row['icao'] for row in high_stats) or 'none'}**.",
        f"- Низкая статистическая надёжность у: **{', '.join(row['icao'] for row in low_stats) or 'none'}**.",
        f"- `ready now`: **{', '.join(row['icao'] for row in ready) or 'none'}**.",
        f"- `need more history`: **{', '.join(row['icao'] for row in need_history) or 'none'}**.",
        f"- `hold`: **{', '.join(row['icao'] for row in hold) or 'none'}**.",
        f"- `separate gate required`: **{', '.join(row['icao'] for row in gated) or 'none'}**.",
        f"- Самые надёжные по robustness сейчас: **{', '.join(row['icao'] for row in best)}**.",
        f"- Самые слабые по robustness: **{', '.join(row['icao'] for row in worst)}**.",
        f"- Хрупкие псевдолидеры: **{', '.join(row['icao'] for row in fragile) or 'none'}**.",
        f"- Ни один город не должен использоваться как единственное доказательство улучшения; `ready now` может оставаться пустым.",
        f"- Основной trust-драйвер сейчас — не raw MAE, а сочетание sample size, CI ширины и rolling stability.",
        f"- Late-day / locked regime по-прежнему всплывает как regime-change warning у части проблемных городов.",
        f"- Города с красивыми closeout-цифрами на маленьком sample автоматически не считаются proof points.",
        f"- Confidence-ready слой всё ещё ограничен: даже там, где quality выглядит прилично, monotonicity часто не доказана.",
    ]

    if generated_at is None:
        generated_at = datetime.now(timezone.utc)

    lines = [
        "# Polymeteo City Decision-Grade Analysis",
        "",
        f"_Generated at {generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Executive summary",
        "",
        "\n".join(executive_lines),
        "",
        "## City summary table",
        "",
        render_table(
            [
                "City",
                "ICAO",
                "n",
                "MAE",
                "MAE CI",
                "Bias",
                "Bias CI",
                "Hit-rate",
                "Hit-rate CI",
                "Overforecast",
                "Over CI",
                "Stat rel",
                "Trust",
                "Eligibility",
                "Stability score",
                "Robustness rank",
            ],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    metric_or_blank(row["mae"]),
                    row["mae_ci"],
                    metric_or_blank(row["bias"]),
                    row["bias_ci"],
                    pct(row["contract_hit_rate"]),
                    row["hit_rate_ci"],
                    pct(row["overforecast_share"]),
                    row["overforecast_ci"],
                    row["statistical_reliability"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    metric_or_blank(row["stability_score"]),
                    row["overall_robustness_rank"],
                ]
                for row in rows
            ],
        ),
        "",
        "## Best by robustness",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Quality rank", "Stability rank", "Confidence rank", "Sample rank", "Robustness rank"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["quality_rank"],
                    row["stability_rank"],
                    row["confidence_rank"],
                    row["sample_adequacy_rank"],
                    row["overall_robustness_rank"],
                ]
                for row in best
            ],
        ),
        "",
        "## Statistical reliability",
        "",
        render_table(
            ["City", "ICAO", "n", "MAE CI", "Bias CI", "Hit-rate CI", "Overforecast CI", "Statistical reliability", "Sample note"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    row["mae_ci"],
                    row["bias_ci"],
                    row["hit_rate_ci"],
                    row["overforecast_ci"],
                    row["statistical_reliability"],
                    row["sample_note"],
                ]
                for row in rows
            ],
        ),
        "",
        "## Low statistical reliability",
        "",
        render_table(
            ["City", "ICAO", "Why", "Do not conclude"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["statistical_reliability_reason"],
                    "yes",
                ]
                for row in low_stats
            ],
        ),
        "",
        "## Do not make strong conclusions",
        "",
        f"- Пока не делать сильных выводов по: **{', '.join(row['icao'] for row in low_stats) or 'none'}**.",
        "- Маленький sample и широкие CI здесь важнее красивых текущих closeout-метрик.",
        "",
        "## Trust level criteria",
        "",
        "- `high`: sample уже достаточен, CI не слишком широкие, confidence-поведение не выглядит сломанным, нет явного raw-vs-robustness конфликта.",
        "- `medium`: профиль уже полезен для чтения, но устойчивость и доверие ещё не железные.",
        "- `low`: sample маленький, метрики плавают, confidence/regime profile ещё не позволяет делать сильные выводы.",
        "",
        "## Worst by robustness",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["promotion_reason"],
                ]
                for row in worst
            ],
        ),
        "",
        "## Fragile winners",
        "",
        render_table(
            ["City", "ICAO", "Raw quality rank", "Trust", "Eligibility", "Why not a proof point"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["quality_rank"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["sample_note"] if row["promotion_eligibility"] == "need more history" else row["promotion_reason"],
                ]
                for row in fragile
            ],
        ),
        "",
        "## Rolling stability / drift audit",
        "",
        render_table(
            ["City", "ICAO", "Daily stability", "Rolling week spread", "Closeout consistency", "Drift", "Regime warning", "Hidden instability"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["daily_stability_status"],
                    metric_or_blank(row["rolling_week_stability"]),
                    metric_or_blank(row["closeout_consistency"]),
                    row["drift_detection"],
                    row["regime_change_warning"] or "",
                    "yes" if row["raw_vs_robust_conflict"] or row["regime_change_warning"] else "",
                ]
                for row in rows
            ],
        ),
        "",
        "## Average metric hides instability",
        "",
        render_table(
            ["City", "ICAO", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["raw_vs_robust_conflict_reason"] or row["regime_change_warning"],
                ]
                for row in hidden_instability
            ],
        ),
        "",
        "## Promotion blocks",
        "",
        f"- `ready now`: **{', '.join(row['icao'] for row in ready) or 'none'}**",
        f"- `need more history`: **{', '.join(row['icao'] for row in need_history) or 'none'}**",
        f"- `hold`: **{', '.join(row['icao'] for row in hold) or 'none'}**",
        f"- `separate gate required`: **{', '.join(row['icao'] for row in gated) or 'none'}**",
        "",
        "## Method notes",
        "",
        "- MAE и bias intervals даны как bootstrap-based approximate 95% bounds; при маленьком n их нужно читать именно как uncertainty hint, а не как строгий asymptotic CI.",
        "- Contract hit-rate и overforecast share intervals даны через Wilson bounds.",
        "- Rolling stability сейчас считается по closeout dates внутри текущего доступного куска истории; dataset всё ещё покрывает только `2026-04`, так что month-to-month trust честно ограничен.",
        "",
        "## Artifacts",
        "",
        f"- Summary CSV: `{summary_csv_path}`",
        f"- CI CSV: `{ci_csv_path}`",
        f"- Report MD: `{report_path}`",
    ]
    return "\n".join(lines) + "\n"
