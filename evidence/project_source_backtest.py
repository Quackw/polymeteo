from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Sequence

from evidence.project_backtest_verification import run_source_verification_backtest
from forecast.project_confidence import apply_source_quality_confidence_adjustment


def _safe_float(value):
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rate(num: int, den: int) -> Optional[float]:
    if den <= 0:
        return None
    return round(num / den, 3)


def _mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return round(sum(values) / len(values), 3)


def _row_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    entries = [dict(row) for row in rows]
    tmax_errors = []
    peak_errors = []
    for row in entries:
        tmax_error = _safe_float(row.get("tmax_absolute_error"))
        if tmax_error is not None:
            tmax_errors.append(abs(tmax_error))
        peak_error = _safe_float(row.get("peak_timing_error"))
        if peak_error is not None:
            peak_errors.append(abs(peak_error))
    taf_flags = [row.get("taf_support_flag") for row in entries if row.get("taf_support_flag") is not None]
    nowcast_hits = [bool(row.get("nowcast_hit_flag")) for row in entries if row.get("nowcast_hit_flag") is not None]
    stale_count = len(
        [
            row
            for row in entries
            if "stale_metar" in (row.get("source_qc_snapshot") or {}).get("stale_flags", [])
            or (_safe_float(row.get("metar_age_at_issue")) or 0.0) >= 35.0
        ]
    )
    false_upside_count = len([row for row in entries if row.get("false_upside_after_closeout_flag")])
    wu_div_count = len(
        [
            row
            for row in entries
            if "wu_metar_divergence" in (row.get("source_qc_snapshot") or {}).get("source_conflict_flags", [])
        ]
    )
    pws_div_count = len(
        [
            row
            for row in entries
            if "pws_metar_divergence" in (row.get("source_qc_snapshot") or {}).get("source_conflict_flags", [])
        ]
    )
    parse_fail_count = len(
        [
            row
            for row in entries
            if (row.get("source_qc_snapshot") or {}).get("parse_flags")
        ]
    )
    return {
        "row_count": len(entries),
        "tmax_mae": _mean(tmax_errors),
        "peak_timing_mae": _mean(peak_errors),
        "stale_data_rate": _rate(stale_count, len(entries)),
        "taf_support_rate": _rate(sum(1 for flag in taf_flags if flag), len(taf_flags)) if taf_flags else None,
        "nowcast_support_rate": _rate(sum(1 for flag in nowcast_hits if flag), len(nowcast_hits)) if nowcast_hits else None,
        "wu_metar_divergence_rate": _rate(wu_div_count, len(entries)),
        "pws_metar_divergence_rate": _rate(pws_div_count, len(entries)),
        "parse_failure_rate": _rate(parse_fail_count, len(entries)),
        "false_upside_after_closeout_rate": _rate(false_upside_count, len(entries)),
    }


def _regime_labels(row: Dict) -> Dict[str, str]:
    source_qc = row.get("source_qc_snapshot") or {}
    phase = str(row.get("issued_phase") or "unknown")
    metar_age = _safe_float(row.get("metar_age_at_issue"))
    model_spread = _safe_float(row.get("model_spread_at_issue"))
    return {
        "issued_phase": phase,
        "obs_regime": "stale_obs" if "stale_metar" in source_qc.get("stale_flags", []) or (metar_age is not None and metar_age >= 35.0) else "fresh_obs",
        "spread_regime": "high_spread" if model_spread is not None and model_spread >= 2.0 else "low_spread",
        "weather_regime": "rain_ts" if row.get("realized_rain_flag") or row.get("realized_ts_flag") else "dry",
        "closeout_regime": "closeout" if row.get("closeout_mode_at_issue") else "growth",
    }


def run_city_day_backtest(rows: Iterable[Dict]) -> List[Dict]:
    per_city: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        per_city[str(row.get("icao") or "")].append(dict(row))
    result = []
    for icao, scoped in sorted(per_city.items()):
        if not icao:
            continue
        metrics = _row_metrics(scoped)
        result.append({"scope": "city_day_backtest", "segment": "icao", "segment_value": icao, **metrics})
    return result


def run_source_backtest(rows: Iterable[Dict]) -> List[Dict]:
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in rows:
        source_qc = row.get("source_qc_snapshot") or {}
        grouped[("metar_freshness", "stale" if "stale_metar" in source_qc.get("stale_flags", []) else "fresh")].append(dict(row))
        grouped[("taf_present", str(bool(row.get("taf_present_at_issue"))))].append(dict(row))
        grouped[("wu_available", str(row.get("wu_age_at_issue") is not None))].append(dict(row))
        grouped[("pws_available", str(row.get("pws_age_at_issue") is not None))].append(dict(row))
        grouped[("nearby_support", str(row.get("nearby_supported_flag")))].append(dict(row))
        grouped[("source_quality_grade", str(source_qc.get("source_quality_grade") or "unknown"))].append(dict(row))
    result = []
    for (segment, value), scoped in sorted(grouped.items()):
        metrics = _row_metrics(scoped)
        result.append({"scope": "source_backtest", "segment": segment, "segment_value": value, **metrics})
    return result


def run_regime_backtest(rows: Iterable[Dict]) -> List[Dict]:
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in rows:
        labels = _regime_labels(row)
        for segment, value in labels.items():
            grouped[(segment, value)].append(dict(row))
    result = []
    for (segment, value), scoped in sorted(grouped.items()):
        metrics = _row_metrics(scoped)
        result.append({"scope": "regime_backtest", "segment": segment, "segment_value": value, **metrics})
    return result


def compare_confidence_before_after(rows: Iterable[Dict]) -> Dict[str, object]:
    replay = run_source_verification_backtest(rows, warmup_rows=3)
    replay_rows = replay.get("rows") or []
    adjusted_rows: List[Dict] = []
    for row in replay_rows:
        base_conf = _safe_float(row.get("confidence_at_issue"))
        if base_conf is None:
            continue
        source_qc = row.get("source_qc_snapshot") or {}
        reliability_before = {
            "reliability_score": row.get("reliability_score_before"),
            "reliability_bucket": row.get("reliability_bucket_before"),
            "weak_sample_flag": row.get("weak_sample_flag_before"),
            "usable_verified_sample_size": row.get("usable_verified_sample_size_before"),
            "taf_support_rate": row.get("taf_support_rate_before"),
            "wu_support_rate": row.get("wu_support_rate_before"),
            "pws_support_rate": row.get("pws_support_rate_before"),
            "nearby_support_rate": row.get("nearby_support_rate_before"),
            "nowcast_hit_rate": row.get("nowcast_hit_rate_before"),
        }
        adjusted = apply_source_quality_confidence_adjustment(
            int(round(base_conf)),
            source_qc=source_qc,
            source_reliability=reliability_before,
            city_code=row.get("icao"),
            regime=row.get("issued_phase"),
            verified_support={
                "taf_support_flag": row.get("taf_support_flag"),
                "wu_supported_flag": row.get("wu_supported_flag"),
                "pws_supported_flag": row.get("pws_supported_flag"),
                "nearby_supported_flag": row.get("nearby_supported_flag"),
            },
        )
        item = dict(row)
        item["confidence_before"] = int(round(base_conf))
        item["confidence_after"] = adjusted
        adjusted_rows.append(item)

    def _over(row, field):
        conf = _safe_float(row.get(field))
        err = _safe_float(row.get("tmax_absolute_error"))
        return conf is not None and err is not None and conf >= 75 and err >= 1.0

    def _under(row, field):
        conf = _safe_float(row.get(field))
        err = _safe_float(row.get("tmax_absolute_error"))
        return conf is not None and err is not None and conf <= 55 and err <= 0.5

    before_over = sum(1 for row in adjusted_rows if _over(row, "confidence_before"))
    after_over = sum(1 for row in adjusted_rows if _over(row, "confidence_after"))
    before_under = sum(1 for row in adjusted_rows if _under(row, "confidence_before"))
    after_under = sum(1 for row in adjusted_rows if _under(row, "confidence_after"))
    shifts = [
        float(row["confidence_after"]) - float(row["confidence_before"])
        for row in adjusted_rows
    ]
    return {
        "row_count": len(adjusted_rows),
        "avg_confidence_shift": _mean(shifts),
        "overconfidence_rate_before": _rate(before_over, len(adjusted_rows)),
        "overconfidence_rate_after": _rate(after_over, len(adjusted_rows)),
        "underconfidence_rate_before": _rate(before_under, len(adjusted_rows)),
        "underconfidence_rate_after": _rate(after_under, len(adjusted_rows)),
        "rows": adjusted_rows,
    }


def run_source_backtest_suite(rows: Iterable[Dict]) -> Dict[str, object]:
    rows = [dict(row) for row in rows]
    return {
        "summary": _row_metrics(rows),
        "city_day_backtest": run_city_day_backtest(rows),
        "source_backtest": run_source_backtest(rows),
        "regime_backtest": run_regime_backtest(rows),
        "confidence_calibration_comparison": compare_confidence_before_after(rows),
    }
