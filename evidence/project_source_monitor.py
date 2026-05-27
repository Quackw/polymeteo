from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Sequence

from forecast.project_confidence_calibration import run_confidence_calibration_diagnostics
from evidence.project_source_stratification import build_verification_completeness_rows


KEY_FIELDS = [
    "taf_support_flag",
    "wu_supported_flag",
    "pws_supported_flag",
    "nearby_supported_flag",
    "peak_timing_error",
    "realized_rain_flag",
    "realized_ts_flag",
]


def _rate(num: int, den: int):
    if den <= 0:
        return None
    return round(num / den, 3)


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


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


def build_verification_daily_trend(rows: Iterable[Dict]) -> List[Dict]:
    rows = [dict(row) for row in rows]
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("date_local") or "unknown")].append(row)
    result = []
    for date_local, scoped in sorted(grouped.items()):
        total = len(scoped)
        usable = sum(1 for row in scoped if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"})
        live_rows = sum(1 for row in scoped if not str(row.get("row_id") or "").startswith("backfill:"))
        backfill_rows = total - live_rows
        row = {
            "date_local": date_local,
            "row_count": total,
            "usable_row_count": usable,
            "usable_row_rate": _rate(usable, total),
            "live_row_count": live_rows,
            "live_row_rate": _rate(live_rows, total),
            "backfill_row_count": backfill_rows,
            "backfill_row_rate": _rate(backfill_rows, total),
            "grade_a_rate": _rate(sum(1 for item in scoped if item.get("verification_quality_grade") == "A"), total),
            "grade_b_rate": _rate(sum(1 for item in scoped if item.get("verification_quality_grade") == "B"), total),
            "grade_c_rate": _rate(sum(1 for item in scoped if item.get("verification_quality_grade") == "C"), total),
            "grade_d_rate": _rate(sum(1 for item in scoped if item.get("verification_quality_grade") == "D"), total),
            "grade_f_rate": _rate(sum(1 for item in scoped if item.get("verification_quality_grade") == "F"), total),
        }
        for field_name in KEY_FIELDS:
            row[f"{field_name}_non_null_rate"] = _rate(sum(1 for item in scoped if item.get(field_name) is not None), total)
        result.append(row)
    return result


def build_city_support_trend(rows: Iterable[Dict]) -> List[Dict]:
    rows = [dict(row) for row in rows]
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in rows:
        key = (str(row.get("date_local") or "unknown"), str(row.get("icao") or ""))
        grouped[key].append(row)
    result = []
    for (date_local, icao), scoped in sorted(grouped.items()):
        total = len(scoped)
        result.append(
            {
                "date_local": date_local,
                "icao": icao,
                "row_count": total,
                "taf_support_non_null_rate": _rate(sum(1 for item in scoped if item.get("taf_support_flag") is not None), total),
                "taf_support_true_rate": _rate(sum(1 for item in scoped if item.get("taf_support_flag") is True), total),
                "wu_support_non_null_rate": _rate(sum(1 for item in scoped if item.get("wu_supported_flag") is not None), total),
                "wu_support_true_rate": _rate(sum(1 for item in scoped if item.get("wu_supported_flag") is True), total),
                "pws_support_non_null_rate": _rate(sum(1 for item in scoped if item.get("pws_supported_flag") is not None), total),
                "pws_support_true_rate": _rate(sum(1 for item in scoped if item.get("pws_supported_flag") is True), total),
                "nearby_support_rate": _rate(sum(1 for item in scoped if item.get("nearby_supported_flag") is True), total),
                "usable_row_rate": _rate(sum(1 for item in scoped if str(item.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}), total),
            }
        )
    return result


def build_sparse_field_monitor(rows: Iterable[Dict]) -> List[Dict]:
    return build_verification_completeness_rows(rows)


def build_grade_distribution_trend(rows: Iterable[Dict]) -> List[Dict]:
    rows = [dict(row) for row in rows]
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in rows:
        key = (str(row.get("date_local") or "unknown"), str(row.get("verification_quality_grade") or "unknown").upper())
        grouped[key].append(row)
    by_date: Dict[str, int] = defaultdict(int)
    for row in rows:
        by_date[str(row.get("date_local") or "unknown")] += 1

    result = []
    for (date_local, grade), scoped in sorted(grouped.items()):
        total = by_date.get(date_local) or 0
        result.append(
            {
                "date_local": date_local,
                "verification_quality_grade": grade,
                "row_count": len(scoped),
                "row_rate": _rate(len(scoped), total),
            }
        )
    return result


def build_calibration_movement_over_time(rows: Iterable[Dict]) -> List[Dict]:
    ordered_rows = sorted(
        [dict(row) for row in rows],
        key=lambda item: (str(item.get("date_local") or ""), str(item.get("icao") or ""), str(item.get("issued_at_utc") or "")),
    )
    unique_dates = sorted({str(row.get("date_local") or "") for row in ordered_rows if row.get("date_local")})
    result = []
    for date_local in unique_dates:
        scoped = [row for row in ordered_rows if str(row.get("date_local") or "") <= date_local]
        calibration = run_confidence_calibration_diagnostics(scoped)
        overall = calibration.get("overall") or {}
        result.append(
            {
                "date_local": date_local,
                "row_count": overall.get("row_count"),
                "excluded_row_count": overall.get("excluded_row_count"),
                "avg_confidence_shift": overall.get("avg_confidence_shift"),
                "overconfidence_rate_before": overall.get("overconfidence_rate_before"),
                "overconfidence_rate_after": overall.get("overconfidence_rate_after"),
                "underconfidence_rate_before": overall.get("underconfidence_rate_before"),
                "underconfidence_rate_after": overall.get("underconfidence_rate_after"),
            }
        )
    return result


def build_live_verification_monitor_report(
    *,
    daily_trend_rows: Sequence[Dict],
    sparse_field_rows: Sequence[Dict],
    grade_distribution_rows: Sequence[Dict],
    city_support_rows: Sequence[Dict],
    calibration_trend_rows: Sequence[Dict],
) -> str:
    first_daily = daily_trend_rows[0] if daily_trend_rows else {}
    last_daily = daily_trend_rows[-1] if daily_trend_rows else {}
    grade_by_latest = {
        row["verification_quality_grade"]: row
        for row in grade_distribution_rows
        if row.get("date_local") == last_daily.get("date_local")
    }
    return "\n".join(
        [
            "# Live verification accumulation monitor",
            "",
            "## Executive summary",
            f"- Rows tracked across dates: **{sum(int(row.get('row_count') or 0) for row in daily_trend_rows)}**.",
            f"- Live vs backfill rows: **{sum(int(row.get('live_row_count') or 0) for row in daily_trend_rows)} live / {sum(int(row.get('backfill_row_count') or 0) for row in daily_trend_rows)} backfill**.",
            f"- Latest day usable-row rate: **{_pct(last_daily.get('usable_row_rate')) or 'n/a'}**.",
            f"- Sparse-field bottlenecks remain: **{', '.join(row['field_name'] for row in sparse_field_rows[:4]) or 'none'}**.",
            f"- Latest grade mix: **A={_pct((grade_by_latest.get('A') or {}).get('row_rate')) or '0.0%'} / B={_pct((grade_by_latest.get('B') or {}).get('row_rate')) or '0.0%'} / C={_pct((grade_by_latest.get('C') or {}).get('row_rate')) or '0.0%'} / D={_pct((grade_by_latest.get('D') or {}).get('row_rate')) or '0.0%'} / F={_pct((grade_by_latest.get('F') or {}).get('row_rate')) or '0.0%'}**.",
            f"- TAF/WU/PWS support fields vs earliest date: **{_pct(last_daily.get('taf_support_flag_non_null_rate')) or '0.0%'} / {_pct(last_daily.get('wu_supported_flag_non_null_rate')) or '0.0%'} / {_pct(last_daily.get('pws_supported_flag_non_null_rate')) or '0.0%'}** now, versus **{_pct(first_daily.get('taf_support_flag_non_null_rate')) or '0.0%'} / {_pct(first_daily.get('wu_supported_flag_non_null_rate')) or '0.0%'} / {_pct(first_daily.get('pws_supported_flag_non_null_rate')) or '0.0%'}** earliest.",
            "",
            "## Daily completeness trend",
            render_table(
                ["Date", "Rows", "Live", "Backfill", "Usable", "TAF", "WU", "PWS", "Peak timing", "Rain", "TS"],
                [
                    [
                        row["date_local"],
                        row["row_count"],
                        _pct(row.get("live_row_rate")),
                        _pct(row.get("backfill_row_rate")),
                        _pct(row.get("usable_row_rate")),
                        _pct(row.get("taf_support_flag_non_null_rate")),
                        _pct(row.get("wu_supported_flag_non_null_rate")),
                        _pct(row.get("pws_supported_flag_non_null_rate")),
                        _pct(row.get("peak_timing_error_non_null_rate")),
                        _pct(row.get("realized_rain_flag_non_null_rate")),
                        _pct(row.get("realized_ts_flag_non_null_rate")),
                    ]
                    for row in daily_trend_rows
                ],
            ),
            "",
            "## Sparse-field monitor",
            render_table(
                ["Field", "Non-null", "Cities affected", "Cause", "Fix first"],
                [
                    [
                        row["field_name"],
                        _pct(row.get("non_null_rate")),
                        row.get("cities_affected") or "-",
                        row.get("cause") or "",
                        row.get("fix_first") or "",
                    ]
                    for row in sparse_field_rows
                ],
            ),
            "",
            "## Grade distribution monitor",
            render_table(
                ["Date", "Grade", "Rows", "Rate"],
                [
                    [
                        row["date_local"],
                        row["verification_quality_grade"],
                        row["row_count"],
                        _pct(row.get("row_rate")),
                    ]
                    for row in grade_distribution_rows
                ],
            ),
            "",
            "## City-by-city support trend",
            render_table(
                ["Date", "ICAO", "Rows", "Usable", "TAF seen", "WU seen", "PWS seen", "Nearby support"],
                [
                    [
                        row["date_local"],
                        row["icao"],
                        row["row_count"],
                        _pct(row.get("usable_row_rate")),
                        _pct(row.get("taf_support_non_null_rate")),
                        _pct(row.get("wu_support_non_null_rate")),
                        _pct(row.get("pws_support_non_null_rate")),
                        _pct(row.get("nearby_support_rate")),
                    ]
                    for row in city_support_rows[:40]
                ],
            ),
            "",
            "## Calibration movement over time",
            render_table(
                ["Date", "Eval rows", "Shift", "Overconf before", "Overconf after", "Underconf before", "Underconf after"],
                [
                    [
                        row["date_local"],
                        row["row_count"],
                        row.get("avg_confidence_shift"),
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        _pct(row.get("underconfidence_rate_before")),
                        _pct(row.get("underconfidence_rate_after")),
                    ]
                    for row in calibration_trend_rows
                ],
            ),
        ]
    ) + "\n"
