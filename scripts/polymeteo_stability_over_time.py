from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv
from scripts.polymeteo_city_quality_analysis import ensure_runtime_modes
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows
from scripts.polymeteo_temperature_calibration_backtest import combined_metrics, enrich_station_day_rows, load_station_peak_hours


REPORT_PATH = Path("reports/analysis/polymeteo_stability_over_time.md")
CSV_PATH = Path("reports/analysis/polymeteo_stability_over_time.csv")


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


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


def build_daily_rows(rows: Sequence[Dict], scope: str, city: str, icao: str) -> List[Dict]:
    by_date: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        by_date[str(row["localdate"])].append(row)
    result = []
    for localdate, scoped_rows in sorted(by_date.items()):
        metrics = combined_metrics(scoped_rows)
        known_conf = [float(row["confidence"]) for row in scoped_rows if row.get("confidence") is not None]
        high_conf_share = (
            len([row for row in scoped_rows if row.get("confidence_bucket") == "75+"]) / metrics["n"]
            if metrics["n"]
            else None
        )
        result.append(
            {
                "scope": scope,
                "city": city,
                "icao": icao,
                "localdate": localdate,
                "n": metrics["n"],
                "mae": metrics["mae"],
                "bias": metrics["bias"],
                "contract_hit_rate": metrics["contract_hit_rate"],
                "avg_confidence": mean(known_conf),
                "high_conf_share": high_conf_share,
            }
        )
    return result


def rolling_windows(rows: Sequence[Dict], window: int = 3) -> List[Tuple[List[Dict], str, str]]:
    if len(rows) < window:
        return []
    ordered = sorted(rows, key=lambda row: row["localdate"])
    result = []
    for idx in range(len(ordered) - window + 1):
        chunk = ordered[idx : idx + window]
        result.append((chunk, chunk[0]["localdate"], chunk[-1]["localdate"]))
    return result


def summarize_stability(daily_rows: Sequence[Dict]) -> Dict[str, object]:
    if len(daily_rows) < 3:
        return {
            "daily_points": len(daily_rows),
            "daily_mae_spread": None,
            "daily_hit_spread": None,
            "daily_conf_spread": None,
            "rolling_mae_spread": None,
            "status": "insufficient_data",
            "status_reason": "меньше 3 дат; rolling stability пока не измерима",
        }
    maes = [float(row["mae"]) for row in daily_rows if row.get("mae") is not None]
    hits = [float(row["contract_hit_rate"]) for row in daily_rows if row.get("contract_hit_rate") is not None]
    confs = [float(row["avg_confidence"]) for row in daily_rows if row.get("avg_confidence") is not None]
    rolling = []
    for window_rows, start, end in rolling_windows(daily_rows, window=3):
        metrics = combined_metrics(window_rows)
        rolling.append({"window": f"{start}->{end}", "mae": metrics["mae"], "hit_rate": metrics["contract_hit_rate"]})
    rolling_maes = [float(row["mae"]) for row in rolling if row.get("mae") is not None]
    mae_spread = max(maes) - min(maes) if maes else None
    hit_spread = max(hits) - min(hits) if hits else None
    conf_spread = max(confs) - min(confs) if confs else None
    rolling_mae_spread = max(rolling_maes) - min(rolling_maes) if rolling_maes else None

    if (
        mae_spread is not None
        and mae_spread <= 0.30
        and (hit_spread is None or hit_spread <= 0.20)
        and (rolling_mae_spread is None or rolling_mae_spread <= 0.20)
    ):
        status = "stable"
        reason = "дневной и rolling quality меняются умеренно"
    elif mae_spread is not None and mae_spread <= 0.80:
        status = "mixed"
        reason = "есть заметный drift, но он пока не выглядит катастрофическим"
    else:
        status = "fragile"
        reason = "качество сильно плавает по дням; improvement может быть шумом"
    return {
        "daily_points": len(daily_rows),
        "daily_mae_spread": mae_spread,
        "daily_hit_spread": hit_spread,
        "daily_conf_spread": conf_spread,
        "rolling_mae_spread": rolling_mae_spread,
        "status": status,
        "status_reason": reason,
    }


def build_report(summary_rows: Sequence[Dict], daily_rows: Sequence[Dict]) -> str:
    overall = next(row for row in summary_rows if row["scope"] == "overall")
    cities = [row for row in summary_rows if row["scope"] == "city"]
    lines = [
        "# Polymeteo Stability Over Time",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Overall stability",
        "",
        render_table(
            ["Scope", "Daily points", "Daily MAE spread", "Daily hit spread", "Daily confidence spread", "Rolling 3d MAE spread", "Status", "Reason"],
            [[
                "overall",
                overall["daily_points"],
                metric_or_blank(overall["daily_mae_spread"]),
                pct(overall["daily_hit_spread"]),
                metric_or_blank(overall["daily_conf_spread"]),
                metric_or_blank(overall["rolling_mae_spread"]),
                overall["status"],
                overall["status_reason"],
            ]],
        ),
        "",
        "## City stability",
        "",
        render_table(
            ["City", "ICAO", "Daily points", "Daily MAE spread", "Daily hit spread", "Rolling 3d MAE spread", "Status", "Reason"],
            [[
                row["city"],
                row["icao"],
                row["daily_points"],
                metric_or_blank(row["daily_mae_spread"]),
                pct(row["daily_hit_spread"]),
                metric_or_blank(row["rolling_mae_spread"]),
                row["status"],
                row["status_reason"],
            ] for row in cities],
        ),
        "",
        "## Coverage caveats",
        "",
        "- Current dataset covers only one calendar month (`2026-04`), so month-to-month drift cannot be estimated honestly yet.",
        "- ISO week coverage is also too narrow for a meaningful week-to-week comparison; we use daily and rolling 3-day windows instead.",
        "",
        "## Daily rows",
        "",
        render_table(
            ["Scope", "City", "ICAO", "Date", "n", "MAE", "Bias", "Hit-rate", "Avg confidence", "High-conf share"],
            [[
                row["scope"],
                row["city"],
                row["icao"],
                row["localdate"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                metric_or_blank(row["avg_confidence"]),
                pct(row["high_conf_share"]),
            ] for row in daily_rows[:30]],
        ),
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    station_day_rows = ensure_runtime_modes(station_day_rows)

    daily_rows: List[Dict] = []
    daily_rows.extend(build_daily_rows(station_day_rows, "overall", "ALL", "ALL"))
    by_city: Dict[tuple[str, str], List[Dict]] = defaultdict(list)
    for row in station_day_rows:
        by_city[(str(row["city"]), str(row["icao"]))].append(row)
    for (city, icao), rows in sorted(by_city.items()):
        daily_rows.extend(build_daily_rows(rows, "city", city, icao))

    summary_rows = []
    overall_rows = [row for row in daily_rows if row["scope"] == "overall"]
    summary_rows.append({"scope": "overall", "city": "ALL", "icao": "ALL", **summarize_stability(overall_rows)})
    for (city, icao), rows in sorted(by_city.items()):
        city_daily = [row for row in daily_rows if row["scope"] == "city" and row["icao"] == icao]
        summary_rows.append({"scope": "city", "city": city, "icao": icao, **summarize_stability(city_daily)})

    write_csv(REPO_ROOT / CSV_PATH, daily_rows + summary_rows)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(summary_rows, daily_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
