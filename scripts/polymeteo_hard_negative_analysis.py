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


REPORT_PATH = Path("reports/analysis/polymeteo_hard_negative_analysis.md")
CSV_PATH = Path("reports/analysis/polymeteo_hard_negative_analysis.csv")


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


def group_by(rows: Sequence[Dict], field: str) -> Dict[str, List[Dict]]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        value = row.get(field)
        if value in (None, ""):
            continue
        grouped[str(value)].append(row)
    return grouped


def top_segments(rows: Sequence[Dict], field: str, scope: str, min_n: int, limit: int = 10) -> List[Dict]:
    result = []
    for value, scoped_rows in group_by(rows, field).items():
        metrics = combined_metrics(scoped_rows) if scope == "station_day" else calibration_metrics(scoped_rows)
        n = int(metrics.get("n") or 0)
        if n < min_n or metrics.get("mae") is None:
            continue
        result.append({"scope": scope, "segment": field, "segment_value": value, **metrics})
    result.sort(
        key=lambda row: (
            -(float(row["mae"]) if row.get("mae") is not None else -1.0),
            -(abs(float(row["bias"])) if row.get("bias") is not None else -1.0),
            float(row["contract_hit_rate"]) if row.get("contract_hit_rate") is not None else 2.0,
        )
    )
    return result[:limit]


def row_hard_negatives(rows: Sequence[Dict], limit: int = 12) -> List[Dict]:
    scoped = [row for row in rows if row.get("forecast_error") is not None]
    scoped.sort(key=lambda row: abs(float(row["forecast_error"])), reverse=True)
    return scoped[:limit]


def build_report(sections: Dict[str, List[Dict]]) -> str:
    lines = [
        "# Polymeteo Hard-Negative Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Worst cities",
        "",
        render_table(
            ["ICAO", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            [[
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                pct(row["overforecast_share"]),
            ] for row in sections["worst_cities"]],
        ),
        "",
        "## Worst hours",
        "",
        render_table(
            ["Hour", "n", "MAE", "Bias", "Overforecast"],
            [[
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["overforecast_share"]),
            ] for row in sections["worst_hours"]],
        ),
        "",
        "## Worst confidence buckets",
        "",
        render_table(
            ["Bucket", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            [[
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                pct(row["overforecast_share"]),
            ] for row in sections["worst_confidence"]],
        ),
        "",
        "## Worst late-day states",
        "",
        render_table(
            ["Segment", "Value", "n", "MAE", "Bias", "Hit-rate", "Overforecast"],
            [[
                row["segment"],
                row["segment_value"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row.get("contract_hit_rate")),
                pct(row["overforecast_share"]),
            ] for row in sections["worst_late_day"]],
        ),
        "",
        "## Hardest closeout rows",
        "",
        render_table(
            ["City", "ICAO", "Date", "Predicted", "Real", "Error", "Confidence", "Peak regime", "Runtime"],
            [[
                row.get("city"),
                row.get("icao"),
                row.get("localdate"),
                row.get("predictedmax"),
                row.get("realmax"),
                metric_or_blank(row.get("forecast_error")),
                row.get("confidence_bucket") or "unknown",
                row.get("peak_regime"),
                row.get("runtime_mode"),
            ] for row in sections["worst_rows"]],
        ),
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    intraday_rows = ensure_runtime_modes(intraday_rows)
    station_day_rows = ensure_runtime_modes(station_day_rows)

    sections = {
        "worst_cities": top_segments(station_day_rows, "icao", "station_day", min_n=2),
        "worst_hours": top_segments(intraday_rows, "local_hour_bucket", "intraday", min_n=20),
        "worst_confidence": top_segments(station_day_rows, "confidence_bucket", "station_day", min_n=2),
        "worst_late_day": (
            top_segments(intraday_rows, "peak_regime", "intraday", min_n=20)
            + top_segments(intraday_rows, "hours_to_peak_bucket", "intraday", min_n=20)
        )[:12],
        "worst_rows": row_hard_negatives(station_day_rows),
    }

    rows_for_csv: List[Dict] = []
    for section, rows in sections.items():
        for row in rows:
            rows_for_csv.append({"section": section, **row})
    write_csv(REPO_ROOT / CSV_PATH, rows_for_csv)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(sections), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
