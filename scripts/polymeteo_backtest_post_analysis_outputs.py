"""Output helpers for polymeteo_backtest_post_analysis.

These helpers format markdown/CSV artifacts for backtest post-analysis. They do
not alter dataset joins, metric calculations, or trading logic.
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Sequence

from scripts.polymeteo_backtest_post_analysis_semantics import metric_or_blank, pct


def recommended_tests() -> list[str]:
    return [
        "Smoke-test на parsing METAR: temp / dewpoint / phenomena / sky / age_min не должны ломать snapshot flattening.",
        "Unit-test на threshold parsing и outcome mapping: get_outcome-style label для каждой станции должен совпадать с alert_thresholds.",
        "Regression-test на join intraday snapshot -> final day row: последний snapshot станции за день должен матчиться с правильным localdate и error.",
        "Unit-test на MAE / bias / RMSE / contract hit-rate на маленьком synthetic dataset.",
        "Regression-test на BUY/WAIT/NO_TRADE/REDUCE verdict heuristics через evaluate_decision_record.",
        "Smoke-test на narrow model spread + large error cluster detection, чтобы будущие refactor'ы не ломали failure mining.",
        "Smoke-test на stale/degraded path: высокий metar age должен попадать в stale freshness bucket и усиливать risk annotations.",
        "Smoke-test на LTAC station-day join и failure tagging, чтобы особый path не выпадал из post-analysis.",
    ]


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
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
    dataset_summary: Dict,
    station_day_rows: Sequence[Dict],
    intraday_trade_rows: Sequence[Dict],
    intraday_rows: Sequence[Dict],
    metrics_rows: Sequence[Dict],
    failure_rows: Sequence[Dict],
    recommendations: Sequence[str],
    tests_to_add: Sequence[str],
    price_relation: Dict[str, Dict[str, float]],
    signal_compare: Dict[str, Optional[float]],
    *,
    station_bias_table_fn,
) -> str:
    del intraday_rows
    overall = next(row for row in metrics_rows if row["scope"] == "station_day_final" and row["segment"] == "overall")
    overall_intraday = next(row for row in metrics_rows if row["scope"] == "intraday_decision" and row["segment"] == "overall")
    intraday_decision_counts = Counter(row.get("decision_final") for row in intraday_trade_rows)
    station_bias = station_bias_table_fn(station_day_rows)[:8]

    confidence_rows = [
        row for row in metrics_rows
        if row["scope"] == "station_day_final" and row["segment"] == "confidence_bucket"
    ]
    confidence_rows.sort(key=lambda item: item["segment_value"])

    boundary_rows = [
        row for row in metrics_rows
        if row["scope"] == "station_day_final" and row["segment"] == "boundaryriskstatus"
    ]
    boundary_rows.sort(key=lambda item: item["segment_value"])

    failure_preview = failure_rows[:12]

    calibration_lines = []
    if signal_compare.get("n"):
        calibration_lines.append(
            f"- Best vs last signal: n={signal_compare['n']}, "
            f"best hit-rate={metric_or_blank(pct(signal_compare.get('best_hit_rate')), 1)}%, "
            f"last hit-rate={metric_or_blank(pct(signal_compare.get('last_hit_rate')), 1)}%, "
            f"best edge avg={metric_or_blank(pct(signal_compare.get('best_edge_avg')), 1)}%, "
            f"last edge avg={metric_or_blank(pct(signal_compare.get('last_edge_avg')), 1)}%."
        )
    else:
        calibration_lines.append("- Best vs last signal: данных пока мало.")

    if price_relation:
        for bucket, stats in sorted(price_relation.items()):
            calibration_lines.append(
                f"- Market price {bucket}: n={stats['n']}, hit-rate={stats['hit_rate']:.1%}, avg abs error={stats['avg_abs_error']:.2f}°C."
            )
    else:
        calibration_lines.append("- Market odds calibration: direct price coverage пока низкая, много snapshot rows без predicted_contract_price.")

    report = [
        "# Polymeteo Backtest / Post-Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## 1. Сбор датасета",
        "",
        f"- Intraday snapshot rows: **{dataset_summary['snapshot_rows']}**",
        f"- Intraday station-days: **{dataset_summary['snapshot_station_days']}**",
        f"- Daily final rows from forecast_history/statslog: **{dataset_summary['daily_rows']}**",
        f"- Matched station-days for final-day evaluation: **{dataset_summary['matched_station_days']}**",
        f"- Snapshot-only days without final closeout yet: **{dataset_summary['unmatched_snapshot_days']}**",
        f"- Daily-only rows outside current snapshot window: **{dataset_summary['unmatched_daily_days']}**",
        "",
        "Единый dataset собран из `data/backtest_snapshots/*.jsonl` и `forecast_history.json`."
        " Для intraday слоя сохранены snapshot-поля из `write_backtest_snapshot()`, а для итогов дня добавлены `realmax`, `predictedmax`, `error`, contract hit, verdict и финальные consensus/nowcast/boundary/day-state поля.",
        "",
        "## 2. Базовая валидация и метрики",
        "",
        f"- Overall sample size: **{overall['n']}** station-days",
        f"- MAE: **{metric_or_blank(overall['mae'])}°C**",
        f"- Bias: **{metric_or_blank(overall['bias'])}°C**",
        f"- RMSE: **{metric_or_blank(overall['rmse'])}°C**",
        f"- Median absolute error: **{metric_or_blank(overall['median_absolute_error'])}°C**",
        f"- Contract hit-rate: **{metric_or_blank(pct(overall['contract_hit_rate']), 1)}%**",
        f"- Overforecast share: **{metric_or_blank(pct(overall['overforecast_rate']), 1)}%**",
        f"- Underforecast share: **{metric_or_blank(pct(overall['underforecast_rate']), 1)}%**",
        f"- Intraday decision sample with closeout: **{overall_intraday['n']}** snapshots",
        f"- Intraday decision mix: **BUY {intraday_decision_counts.get('BUY', 0)} / WAIT {intraday_decision_counts.get('WAIT', 0)} / NO_TRADE {intraday_decision_counts.get('NO_TRADE', 0)}**",
        f"- Intraday BUY accuracy: **{metric_or_blank(pct(overall_intraday['buy_accuracy']), 1)}%**",
        f"- Intraday WAIT accuracy: **{metric_or_blank(pct(overall_intraday['wait_accuracy']), 1)}%**",
        f"- Intraday NO_TRADE accuracy: **{metric_or_blank(pct(overall_intraday['no_trade_accuracy']), 1)}%**",
        "",
        "### Худший bias по станциям",
        "",
        markdown_table(
            ["ICAO", "Bias", "MAE", "n"],
            [[icao, f"{bias:.2f}", f"{mae:.2f}", n] for icao, bias, mae, n in station_bias],
        ),
        "",
        "### Confidence buckets",
        "",
        markdown_table(
            ["Bucket", "n", "MAE", "Hit-rate", "Bias"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(row["bias"]),
                ]
                for row in confidence_rows
            ],
        ),
        "",
        "### Boundary risk buckets",
        "",
        markdown_table(
            ["Boundary", "n", "MAE", "Hit-rate", "Bias"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(row["bias"]),
                ]
                for row in boundary_rows
            ],
        ),
        "",
        "## 3. Калибровка сигнала",
        "",
        *calibration_lines,
        "",
        "Дополнительно проверены режимы `confidence`, `safetypriority`, `locked`, `consensusstatus`, `nowcaststatus`, `boundaryriskstatus`, `daystate`, `freshness_bucket`, `model_range_bucket`; все агрегаты выгружены в CSV.",
        "",
        "## 4. Поиск провальных паттернов",
        "",
        markdown_table(
            ["Cluster", "ICAO", "Date", "Error", "Decision", "Boundary", "Nowcast", "Note"],
            [
                [
                    row["cluster_type"],
                    row["icao"],
                    row["localdate"],
                    f"{row['error']:.2f}",
                    row["decision"],
                    row["boundaryriskstatus"],
                    row["nowcaststatus"],
                    row["note"],
                ]
                for row in failure_preview
            ],
        ),
        "",
        "Top failure clusters отдельно включают:",
        "",
        "- станции с худшим bias;",
        "- крупные absolute-error дни;",
        "- плохие BUY;",
        "- WAIT, которые пропустили хороший контракт;",
        "- узкий model spread при большой фактической ошибке;",
        "- locked/peak ошибки;",
        "- stalling/unstable rebound дни;",
        "- moisture / fog / stratus proxy cases;",
        "- LTAC и другие нестабильные source cases.",
        "",
        "## 5. Рекомендации без опасных рефакторов",
        "",
    ]
    report.extend([f"{index}. {item}" for index, item in enumerate(recommendations, start=1)])
    report.extend(["", "## Safe tests before logic tuning", ""])
    report.extend([f"- {item}" for item in tests_to_add])
    report.extend(
        [
            "",
            "## Notes",
            "",
            "- Daily trading-decision accuracy из `forecast_history.json` пока редкая и перекошена в `NO_TRADE`; поэтому BUY/WAIT дополнительно оцениваются по matched intraday snapshots с финальным closeout дня.",
            "- Для stale/degraded runtime в snapshot-истории нет полного runtime-status поля, поэтому используется практичный proxy через `metar.age_min`, `safety_status` и missing prices.",
            "- CAPE как отдельное поле в snapshot/statslog сейчас не сохраняется, поэтому этот паттерн нельзя надёжно сегментировать без расширения датасета.",
        ]
    )
    return "\n".join(report) + "\n"


def write_csv(path: Path, rows: Sequence[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
