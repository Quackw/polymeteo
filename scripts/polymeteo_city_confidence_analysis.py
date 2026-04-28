from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv
from scripts.polymeteo_city_quality_analysis import build_city_summary_rows, ensure_runtime_modes
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows
from scripts.polymeteo_temperature_calibration_backtest import combined_metrics, enrich_station_day_rows, load_station_peak_hours


REPORT_PATH = Path("reports/analysis/polymeteo_city_confidence_analysis.md")
BUCKETS_CSV_PATH = Path("reports/analysis/polymeteo_city_confidence_buckets.csv")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_city_confidence_summary.csv")

BUCKET_ORDER = ["<55", "55-64", "65-74", "75+", "unknown"]
KNOWN_BUCKET_ORDER = ["<55", "55-64", "65-74", "75+"]
MIN_CITY_N = 3
MIN_BUCKET_N = 2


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
        value = row.get(field) or "unknown"
        grouped[str(value)].append(row)
    return grouped


def bucket_sort_key(bucket: str) -> Tuple[int, str]:
    if bucket in BUCKET_ORDER:
        return (BUCKET_ORDER.index(bucket), bucket)
    return (len(BUCKET_ORDER), bucket)


def bucket_metrics(rows: Sequence[Dict]) -> Dict[str, Dict[str, Optional[float]]]:
    grouped = group_by(rows, "confidence_bucket")
    return {bucket: combined_metrics(scoped_rows) for bucket, scoped_rows in grouped.items()}


def compare_bucket_pair(lower_bucket: str, lower: Dict, higher_bucket: str, higher: Dict) -> Optional[Dict]:
    lower_n = int(lower.get("n") or 0)
    higher_n = int(higher.get("n") or 0)
    lower_mae = lower.get("mae")
    higher_mae = higher.get("mae")
    lower_hit = lower.get("contract_hit_rate")
    higher_hit = higher.get("contract_hit_rate")
    if lower_mae is None or higher_mae is None:
        return None
    mae_violation = float(higher_mae) > float(lower_mae) + 0.05
    hit_violation = (
        lower_hit is not None
        and higher_hit is not None
        and float(higher_hit) + 0.05 < float(lower_hit)
    )
    if not mae_violation and not hit_violation:
        return None
    strength = "hard" if lower_n >= MIN_BUCKET_N and higher_n >= MIN_BUCKET_N else "soft"
    details = []
    if mae_violation:
        details.append(f"MAE {lower_bucket}->{higher_bucket}: {float(lower_mae):.2f}->{float(higher_mae):.2f}")
    if hit_violation:
        details.append(f"hit {lower_bucket}->{higher_bucket}: {pct(lower_hit)}->{pct(higher_hit)}")
    return {
        "strength": strength,
        "lower_bucket": lower_bucket,
        "higher_bucket": higher_bucket,
        "detail": "; ".join(details),
    }


def monotonicity_audit(metrics_by_bucket: Dict[str, Dict]) -> Dict[str, object]:
    buckets = [bucket for bucket in KNOWN_BUCKET_ORDER if bucket in metrics_by_bucket]
    violations: List[Dict] = []
    for lower_bucket, higher_bucket in zip(buckets, buckets[1:]):
        violation = compare_bucket_pair(
            lower_bucket,
            metrics_by_bucket[lower_bucket],
            higher_bucket,
            metrics_by_bucket[higher_bucket],
        )
        if violation:
            violations.append(violation)

    high = metrics_by_bucket.get("75+")
    mid = metrics_by_bucket.get("55-64")
    ceiling_effect = False
    ceiling_reason = ""
    if high and mid and high.get("mae") is not None and mid.get("mae") is not None:
        high_hit = high.get("contract_hit_rate")
        mid_hit = mid.get("contract_hit_rate")
        if float(high["mae"]) > float(mid["mae"]) + 0.05 or (
            high_hit is not None and mid_hit is not None and float(high_hit) + 0.05 < float(mid_hit)
        ):
            ceiling_effect = True
            parts = []
            if float(high["mae"]) > float(mid["mae"]) + 0.05:
                parts.append(f"75+ MAE {float(high['mae']):.2f} хуже 55-64 {float(mid['mae']):.2f}")
            if high_hit is not None and mid_hit is not None and float(high_hit) + 0.05 < float(mid_hit):
                parts.append(f"75+ hit-rate {pct(high_hit)} ниже 55-64 {pct(mid_hit)}")
            ceiling_reason = "; ".join(parts)

    if not buckets:
        status = "insufficient_data"
    elif any(item["strength"] == "hard" for item in violations):
        status = "hard_violation"
    elif violations:
        status = "soft_violation"
    else:
        status = "ok"

    return {
        "status": status,
        "violations": violations,
        "hard_violation_count": len([item for item in violations if item["strength"] == "hard"]),
        "soft_violation_count": len([item for item in violations if item["strength"] == "soft"]),
        "ceiling_effect": ceiling_effect,
        "ceiling_reason": ceiling_reason,
    }


def high_conf_regime_flags(rows: Sequence[Dict]) -> Dict[str, object]:
    high_rows = [row for row in rows if row.get("confidence_bucket") == "75+"]
    if not high_rows:
        return {
            "high_conf_n": 0,
            "all_high_conf_late_day": False,
            "all_high_conf_stale_or_degraded": False,
        }
    late_day = []
    stale_or_degraded = []
    for row in high_rows:
        local_hour = row.get("local_hour_float")
        peak_regime = row.get("peak_regime")
        runtime_mode = row.get("runtime_mode")
        late_day.append(bool(local_hour is not None and float(local_hour) >= 16 and peak_regime == "past_peak_or_locked"))
        stale_or_degraded.append(runtime_mode in {"stale", "degraded"})
    return {
        "high_conf_n": len(high_rows),
        "all_high_conf_late_day": bool(high_rows) and all(late_day),
        "all_high_conf_stale_or_degraded": bool(high_rows) and all(stale_or_degraded),
    }


def recommendation_for_city(city_row: Dict, metrics_by_bucket: Dict[str, Dict], audit: Dict[str, object], regime_flags: Dict[str, object]) -> Tuple[str, str]:
    station_day_n = int(city_row.get("station_day_n") or 0)
    confidence_status = city_row.get("confidence_status")
    high = metrics_by_bucket.get("75+")
    mid = metrics_by_bucket.get("55-64")
    high_n = int(high.get("n") or 0) if high else 0
    mid_n = int(mid.get("n") or 0) if mid else 0

    if station_day_n < MIN_CITY_N:
        return "insufficient_data", "слишком мало validated closeout history"
    if confidence_status == "adequate":
        return "keep", "high-confidence bucket не хуже mid-confidence и выглядит честно"
    if high_n == 0 and audit["status"] == "ok" and confidence_status in {"usable_mid_only", "insufficient_data"}:
        return "keep", "агрессивного high-confidence почти нет; mid/low buckets не выглядят сломанными"
    if audit["ceiling_effect"] and high_n >= MIN_BUCKET_N and mid_n >= MIN_BUCKET_N:
        return "cap", "75+ хуже 55-64 по MAE или hit-rate; высокий confidence нужно ограничить"
    if audit["ceiling_effect"] and (regime_flags["all_high_conf_late_day"] or regime_flags["all_high_conf_stale_or_degraded"]):
        return "shrink", "высокий confidence ломается в позднем или degraded режиме; лучше не глобальный cap, а shrink/reweight"
    if audit["status"] in {"hard_violation", "soft_violation"}:
        return "rebucket", "confidence buckets нарушают monotonicity и требуют более грубой шкалы"
    if high_n > 0 and confidence_status == "miscalibrated":
        return "cap", "high-confidence bucket переоценивает качество"
    return "keep", "явного city-level доказательства против confidence пока нет"


def build_bucket_rows(station_day_rows: Sequence[Dict]) -> List[Dict]:
    rows: List[Dict] = []
    overall_metrics = bucket_metrics(station_day_rows)
    for bucket, metrics in sorted(overall_metrics.items(), key=lambda item: bucket_sort_key(item[0])):
        rows.append(
            {
                "scope": "overall",
                "city": "ALL",
                "icao": "ALL",
                "segment": "overall",
                "segment_value": "all",
                "confidence_bucket": bucket,
                **metrics,
            }
        )

    city_groups = defaultdict(list)
    for row in station_day_rows:
        city_groups[(row.get("icao"), row.get("city"))].append(row)

    for (icao, city), rows_for_city in sorted(city_groups.items()):
        metrics_by_bucket = bucket_metrics(rows_for_city)
        for bucket, metrics in sorted(metrics_by_bucket.items(), key=lambda item: bucket_sort_key(item[0])):
            rows.append(
                {
                    "scope": "city",
                    "city": city,
                    "icao": icao,
                    "segment": "overall",
                    "segment_value": "all",
                    "confidence_bucket": bucket,
                    **metrics,
                }
            )

        for segment in ("peak_regime", "runtime_mode", "hours_to_peak_bucket"):
            segment_groups = defaultdict(list)
            for row in rows_for_city:
                segment_groups[str(row.get(segment) or "unknown")].append(row)
            for value, scoped_rows in sorted(segment_groups.items()):
                metrics_by_bucket = bucket_metrics(scoped_rows)
                for bucket, metrics in sorted(metrics_by_bucket.items(), key=lambda item: bucket_sort_key(item[0])):
                    rows.append(
                        {
                            "scope": "city_regime",
                            "city": city,
                            "icao": icao,
                            "segment": segment,
                            "segment_value": value,
                            "confidence_bucket": bucket,
                            **metrics,
                        }
                    )
    return rows


def build_summary_rows(city_rows: Sequence[Dict], station_day_rows: Sequence[Dict]) -> List[Dict]:
    city_groups = defaultdict(list)
    for row in station_day_rows:
        city_groups[(row.get("icao"), row.get("city"))].append(row)
    city_lookup = {(row["icao"], row["city"]): row for row in city_rows}

    summary_rows = []
    for (icao, city), rows_for_city in sorted(city_groups.items()):
        city_row = city_lookup[(icao, city)]
        metrics_by_bucket = bucket_metrics(rows_for_city)
        audit = monotonicity_audit(metrics_by_bucket)
        regime_flags = high_conf_regime_flags(rows_for_city)
        recommendation, recommendation_reason = recommendation_for_city(city_row, metrics_by_bucket, audit, regime_flags)
        overused_selection = (
            metrics_by_bucket.get("75+") is not None
            and audit["ceiling_effect"]
            and city_row.get("signal_status") != "best_better"
        )
        summary_rows.append(
            {
                "city": city,
                "icao": icao,
                "station_day_n": city_row.get("station_day_n"),
                "overall_mae": city_row.get("mae"),
                "overall_bias": city_row.get("bias"),
                "overall_hit_rate": city_row.get("contract_hit_rate"),
                "confidence_status": city_row.get("confidence_status"),
                "signal_status": city_row.get("signal_status"),
                "high_conf_n": regime_flags["high_conf_n"],
                "high_conf_mae": metrics_by_bucket.get("75+", {}).get("mae") if metrics_by_bucket.get("75+") else None,
                "high_conf_hit_rate": metrics_by_bucket.get("75+", {}).get("contract_hit_rate") if metrics_by_bucket.get("75+") else None,
                "mid_conf_n": metrics_by_bucket.get("55-64", {}).get("n") if metrics_by_bucket.get("55-64") else 0,
                "mid_conf_mae": metrics_by_bucket.get("55-64", {}).get("mae") if metrics_by_bucket.get("55-64") else None,
                "mid_conf_hit_rate": metrics_by_bucket.get("55-64", {}).get("contract_hit_rate") if metrics_by_bucket.get("55-64") else None,
                "monotonicity_status": audit["status"],
                "hard_violation_count": audit["hard_violation_count"],
                "soft_violation_count": audit["soft_violation_count"],
                "ceiling_effect": audit["ceiling_effect"],
                "ceiling_reason": audit["ceiling_reason"],
                "violations": " | ".join(item["detail"] for item in audit["violations"]),
                "all_high_conf_late_day": regime_flags["all_high_conf_late_day"],
                "all_high_conf_stale_or_degraded": regime_flags["all_high_conf_stale_or_degraded"],
                "confidence_overused_as_selection_signal": overused_selection,
                "recommendation": recommendation,
                "recommendation_reason": recommendation_reason,
            }
        )
    return summary_rows


def build_report(summary_rows: Sequence[Dict], bucket_rows: Sequence[Dict]) -> str:
    overall_rows = [row for row in bucket_rows if row["scope"] == "overall"]
    overall_table = []
    for row in sorted(overall_rows, key=lambda item: bucket_sort_key(item["confidence_bucket"])):
        overall_table.append(
            [
                row["confidence_bucket"],
                row["n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
            ]
        )

    monotonicity_violations = [row for row in summary_rows if row["monotonicity_status"] in {"hard_violation", "soft_violation"}]
    cap_rows = [row for row in summary_rows if row["recommendation"] == "cap"]
    rebucket_rows = [row for row in summary_rows if row["recommendation"] == "rebucket"]
    shrink_rows = [row for row in summary_rows if row["recommendation"] == "shrink"]
    keep_rows = [row for row in summary_rows if row["recommendation"] == "keep"]
    overused_rows = [row for row in summary_rows if row["confidence_overused_as_selection_signal"]]

    city_table = []
    for row in summary_rows:
        city_table.append(
            [
                row["city"],
                row["icao"],
                row["station_day_n"],
                metric_or_blank(row["overall_mae"]),
                row["monotonicity_status"],
                "yes" if row["ceiling_effect"] else "no",
                metric_or_blank(row["high_conf_mae"]),
                metric_or_blank(row["mid_conf_mae"]),
                pct(row["high_conf_hit_rate"]),
                pct(row["mid_conf_hit_rate"]),
                row["recommendation"],
            ]
        )

    lines = [
        "# Polymeteo Confidence Calibration Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Overall bucket table",
        "",
        render_table(["Bucket", "n", "MAE", "Bias", "Hit-rate"], overall_table),
        "",
        "## City confidence map",
        "",
        render_table(
            ["City", "ICAO", "n", "Overall MAE", "Monotonicity", "Ceiling", "75+ MAE", "55-64 MAE", "75+ hit", "55-64 hit", "Recommendation"],
            city_table,
        ),
        "",
        "## Monotonicity violations",
        "",
        render_table(
            ["City", "ICAO", "Status", "Violations"],
            [[row["city"], row["icao"], row["monotonicity_status"], row["violations"] or row["ceiling_reason"]] for row in monotonicity_violations],
        ),
        "",
        "## Cities where confidence is overused as selection signal",
        "",
        render_table(
            ["City", "ICAO", "Why"],
            [[row["city"], row["icao"], row["recommendation_reason"]] for row in overused_rows],
        ),
        "",
        "## Cities where confidence should be capped",
        "",
        render_table(
            ["City", "ICAO", "75+ n", "75+ MAE", "55-64 MAE", "Why"],
            [[row["city"], row["icao"], row["high_conf_n"], metric_or_blank(row["high_conf_mae"]), metric_or_blank(row["mid_conf_mae"]), row["recommendation_reason"]] for row in cap_rows],
        ),
        "",
        "## Cities where confidence should be rebucketed",
        "",
        render_table(
            ["City", "ICAO", "Status", "Why"],
            [[row["city"], row["icao"], row["monotonicity_status"], row["recommendation_reason"]] for row in rebucket_rows],
        ),
        "",
        "## Cities where confidence should be shrunk / reweighted",
        "",
        render_table(
            ["City", "ICAO", "75+ n", "Late-day only", "Stale/degraded only", "Why"],
            [[row["city"], row["icao"], row["high_conf_n"], row["all_high_conf_late_day"], row["all_high_conf_stale_or_degraded"], row["recommendation_reason"]] for row in shrink_rows],
        ),
        "",
        "## Cities where confidence can be left as-is",
        "",
        render_table(
            ["City", "ICAO", "Reason"],
            [[row["city"], row["icao"], row["recommendation_reason"]] for row in keep_rows],
        ),
        "",
        "## Recommendation summary",
        "",
        f"- Overall 75+ bucket is currently not trustworthy enough: MAE **{metric_or_blank(next((row['mae'] for row in overall_rows if row['confidence_bucket']=='75+'), None))}** vs **{metric_or_blank(next((row['mae'] for row in overall_rows if row['confidence_bucket']=='55-64'), None))}** for 55-64.",
        f"- Cities with the clearest cap signal: **{', '.join(row['icao'] for row in cap_rows) or 'none'}**.",
        f"- Cities where confidence is better handled via regime shrink/reweight: **{', '.join(row['icao'] for row in shrink_rows) or 'none'}**.",
        f"- Cities where current evidence supports keeping confidence as-is: **{', '.join(row['icao'] for row in keep_rows) or 'none'}**.",
        "",
        "## Artifacts",
        "",
        f"- Bucket tables CSV: `{BUCKETS_CSV_PATH}`",
        f"- City summary CSV: `{SUMMARY_CSV_PATH}`",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    station_day_rows = ensure_runtime_modes(station_day_rows)
    intraday_rows = ensure_runtime_modes(intraday_rows)
    city_rows = build_city_summary_rows(station_day_rows, intraday_rows)

    bucket_rows = build_bucket_rows(station_day_rows)
    summary_rows = build_summary_rows(city_rows, station_day_rows)

    write_csv(BUCKETS_CSV_PATH, bucket_rows)
    write_csv(SUMMARY_CSV_PATH, summary_rows)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(build_report(summary_rows, bucket_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {BUCKETS_CSV_PATH}")
    print(f"Wrote {SUMMARY_CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
