from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv
from scripts.polymeteo_city_quality_analysis import ensure_runtime_modes
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows, calibration_metrics
from scripts.polymeteo_temperature_calibration_backtest import combined_metrics, enrich_station_day_rows, load_station_peak_hours


REPORT_PATH = Path("reports/analysis/polymeteo_bias_decomposition.md")
CSV_PATH = Path("reports/analysis/polymeteo_bias_decomposition.csv")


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


def metrics_for_scope(rows: Sequence[Dict], scope: str) -> Dict[str, float | int | None]:
    return combined_metrics(rows) if scope == "station_day" else calibration_metrics(rows)


def group_rows(rows: Sequence[Dict], field: str) -> Dict[str, List[Dict]]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        value = row.get(field)
        if value in (None, ""):
            continue
        grouped[str(value)].append(row)
    return grouped


def build_rows(scope: str, rows: Sequence[Dict], segment: str, field: str) -> List[Dict]:
    total_n = len([row for row in rows if row.get("forecast_error") is not None])
    result = []
    for value, scoped_rows in sorted(group_rows(rows, field).items()):
        metrics = metrics_for_scope(scoped_rows, scope)
        bias = metrics.get("bias")
        n = int(metrics.get("n") or 0)
        contribution = (float(bias) * n / total_n) if bias is not None and total_n > 0 else None
        result.append(
            {
                "scope": scope,
                "segment": segment,
                "segment_value": value,
                "n": n,
                "mae": metrics.get("mae"),
                "bias": bias,
                "rmse": metrics.get("rmse"),
                "median_absolute_error": metrics.get("median_absolute_error"),
                "contract_hit_rate": metrics.get("contract_hit_rate"),
                "overforecast_share": metrics.get("overforecast_share"),
                "underforecast_share": metrics.get("underforecast_share"),
                "bias_contribution": contribution,
            }
        )
    return result


def top_by_bias(rows: Sequence[Dict], scope: str, segment: str, limit: int = 10) -> List[Dict]:
    scoped = [row for row in rows if row["scope"] == scope and row["segment"] == segment and row["bias"] is not None]
    scoped.sort(key=lambda row: abs(float(row["bias_contribution"]) if row["bias_contribution"] is not None else 0.0), reverse=True)
    return scoped[:limit]


def build_report(rows: Sequence[Dict]) -> str:
    sections = [
        ("city effect", top_by_bias(rows, "station_day", "city")),
        ("hour-of-day effect", top_by_bias(rows, "intraday", "local_hour")),
        ("confidence effect", top_by_bias(rows, "station_day", "confidence_bucket")),
        ("late-day effect", [row for row in rows if row["scope"] == "intraday" and row["segment"] in {"peak_regime", "hours_to_peak_bucket"}]),
        ("snapshot-state effect", top_by_bias(rows, "station_day", "runtime_mode")),
    ]
    lines = [
        "# Polymeteo Bias Decomposition",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Summary",
        "",
        "- Цель этого pass — понять, какие именно эффекты создают общий системный bias, а не просто перечислить плохие города.",
        "- `bias_contribution` здесь означает вклад сегмента в общий mean error внутри своего scope.",
        "",
    ]
    for title, section_rows in sections:
        lines.extend([f"## {title}", ""])
        if title == "late-day effect":
            section_rows = [
                row for row in section_rows
                if row["segment_value"] in {"past_peak_or_locked", "pre_peak", "1-3h_after_peak", ">3h_after_peak", "peak_window"}
            ]
            section_rows.sort(key=lambda row: abs(float(row["bias_contribution"]) if row["bias_contribution"] is not None else 0.0), reverse=True)
        lines.append(
            render_table(
                ["Segment", "Value", "n", "MAE", "Bias", "Hit-rate", "Overforecast", "Bias contribution"],
                [
                    [
                        row["segment"],
                        row["segment_value"],
                        row["n"],
                        metric_or_blank(row["mae"]),
                        metric_or_blank(row["bias"]),
                        pct(row["contract_hit_rate"]),
                        pct(row["overforecast_share"]),
                        metric_or_blank(row["bias_contribution"]),
                    ]
                    for row in section_rows[:12]
                ],
            )
        )
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    intraday_rows = ensure_runtime_modes(intraday_rows)
    station_day_rows = ensure_runtime_modes(station_day_rows)

    rows: List[Dict] = []
    rows.extend(build_rows("station_day", station_day_rows, "city", "icao"))
    rows.extend(build_rows("intraday", intraday_rows, "local_hour", "local_hour_bucket"))
    rows.extend(build_rows("station_day", station_day_rows, "confidence_bucket", "confidence_bucket"))
    rows.extend(build_rows("intraday", intraday_rows, "peak_regime", "peak_regime"))
    rows.extend(build_rows("intraday", intraday_rows, "hours_to_peak_bucket", "hours_to_peak_bucket"))
    rows.extend(build_rows("station_day", station_day_rows, "runtime_mode", "runtime_mode"))

    write_csv(REPO_ROOT / CSV_PATH, rows)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
