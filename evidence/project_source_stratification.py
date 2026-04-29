from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Sequence


SPARSE_FIELD_FIXES = {
    "taf_support_flag": {
        "cause": "historical rows mostly do not persist TAF support metadata at issue time",
        "fix_first": "persist TAF support snapshot and score it at day close for every live row",
    },
    "wu_supported_flag": {
        "cause": "WU support is only measurable where WU exists and current backfill rows do not archive issue-time WU support",
        "fix_first": "persist WU age/delta/support flags at issue time and keep live verification rows accumulating",
    },
    "pws_supported_flag": {
        "cause": "PWS exists only for a small subset of cities and backfill rows lack issue-time PWS support metadata",
        "fix_first": "persist PWS support flags only for PWS cities and avoid treating missing PWS as generic evidence",
    },
    "peak_timing_error": {
        "cause": "actual peak timestamp is missing in most backfill rows, so peak timing cannot be reconstructed reliably",
        "fix_first": "persist actual local peak time at day close and keep closeout rows tied to the day-max timestamp",
    },
    "realized_rain_flag": {
        "cause": "coverage is healthy; sparse rows would indicate missing realized weather flags in closeout logging",
        "fix_first": "keep realized rain flag mandatory in nightly verification rows",
    },
    "realized_ts_flag": {
        "cause": "coverage is healthy; sparse rows would indicate missing realized thunder flags in closeout logging",
        "fix_first": "keep realized TS flag mandatory in nightly verification rows",
    },
}


def _safe_float(value) -> Optional[float]:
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
    values = [float(value) for value in values if value is not None]
    if not values:
        return None
    return round(sum(values) / len(values), 3)


def _sample_meta(sample_size: int) -> Dict[str, object]:
    weak_sample_flag = sample_size < 5
    if sample_size >= 12:
        caution = "strong"
    elif sample_size >= 6:
        caution = "limited"
    elif sample_size >= 1:
        caution = "weak"
    else:
        caution = "none"
    approx_rate_band_95 = None if sample_size <= 0 else round(0.98 / (sample_size ** 0.5), 3)
    return {
        "sample_size": sample_size,
        "weak_sample_flag": weak_sample_flag,
        "reliability_caution": caution,
        "approx_rate_band_95": approx_rate_band_95,
    }


def _usable_rows(rows: Iterable[Dict]) -> List[Dict]:
    return [
        dict(row)
        for row in rows
        if str((row or {}).get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
    ]


def _regime_labels(row: Dict) -> Dict[str, str]:
    source_qc = row.get("source_qc_snapshot") or {}
    phase = str(row.get("issued_phase") or "unknown")
    metar_age = _safe_float(row.get("metar_age_at_issue"))
    model_spread = _safe_float(row.get("model_spread_at_issue"))
    weather_regime = "dry"
    if row.get("realized_ts_flag"):
        weather_regime = "thunder"
    elif row.get("realized_rain_flag"):
        weather_regime = "rain"
    return {
        "issued_phase": phase,
        "obs_regime": "stale_obs" if "stale_metar" in (source_qc.get("stale_flags") or []) or (metar_age is not None and metar_age >= 35.0) else "fresh_obs",
        "spread_regime": "high_spread" if model_spread is not None and model_spread >= 2.0 else "low_spread",
        "weather_regime": weather_regime,
        "closeout_regime": "closeout" if row.get("closeout_mode_at_issue") else "growth",
    }


def build_verification_completeness_rows(rows: Iterable[Dict]) -> List[Dict]:
    rows = [dict(row) for row in rows]
    total = len(rows)
    result: List[Dict] = []
    for field_name, meta in SPARSE_FIELD_FIXES.items():
        non_null_rows = [row for row in rows if row.get(field_name) is not None]
        missing_rows = [row for row in rows if row.get(field_name) is None]
        cities_affected = sorted({str(row.get("icao") or "") for row in missing_rows if row.get("icao")})
        backfill_missing = sum(1 for row in missing_rows if str(row.get("row_id") or "").startswith("backfill:"))
        cause = meta["cause"]
        if missing_rows and backfill_missing == len(missing_rows):
            cause = f"{meta['cause']}; current sparsity is still almost entirely backfill-driven"
        result.append(
            {
                "field_name": field_name,
                "non_null_count": len(non_null_rows),
                "total_rows": total,
                "non_null_rate": _rate(len(non_null_rows), total),
                "cities_affected": ", ".join(cities_affected),
                "cause": cause,
                "fix_first": meta["fix_first"],
            }
        )
    return result


def build_verification_grade_distribution(rows: Iterable[Dict]) -> List[Dict]:
    rows = [dict(row) for row in rows]
    total = len(rows)
    grades = ["A", "B", "C", "D", "F"]
    result = []
    for grade in grades:
        count = sum(1 for row in rows if str(row.get("verification_quality_grade") or "").upper() == grade)
        result.append(
            {
                "verification_quality_grade": grade,
                "row_count": count,
                "row_rate": _rate(count, total),
            }
        )
    return result


def _group_metrics(rows: Sequence[Dict]) -> Dict[str, object]:
    tmax_errors = [abs(_safe_float(row.get("tmax_absolute_error"))) for row in rows if _safe_float(row.get("tmax_absolute_error")) is not None]
    peak_errors = [abs(_safe_float(row.get("peak_timing_error"))) for row in rows if _safe_float(row.get("peak_timing_error")) is not None]
    overconf = sum(
        1
        for row in rows
        if (_safe_float(row.get("confidence_at_issue")) is not None)
        and (_safe_float(row.get("tmax_absolute_error")) is not None)
        and float(_safe_float(row.get("confidence_at_issue"))) >= 75
        and float(_safe_float(row.get("tmax_absolute_error"))) >= 1.0
    )
    underconf = sum(
        1
        for row in rows
        if (_safe_float(row.get("confidence_at_issue")) is not None)
        and (_safe_float(row.get("tmax_absolute_error")) is not None)
        and float(_safe_float(row.get("confidence_at_issue"))) <= 55
        and float(_safe_float(row.get("tmax_absolute_error"))) <= 0.5
    )
    meta = _sample_meta(len(rows))
    return {
        **meta,
        "tmax_mae": _mean(tmax_errors),
        "peak_timing_mae": _mean(peak_errors),
        "overconfidence_rate": _rate(overconf, len(rows)),
        "underconfidence_rate": _rate(underconf, len(rows)),
        "false_upside_after_closeout_rate": _rate(
            sum(1 for row in rows if row.get("false_upside_after_closeout_flag")),
            len(rows),
        ),
    }


def build_source_regime_reliability(rows: Iterable[Dict]) -> List[Dict]:
    usable_rows = _usable_rows(rows)
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    source_extractors = {
        "metar": lambda row: {
            "available": True,
            "support": not ("stale_metar" in ((row.get("source_qc_snapshot") or {}).get("stale_flags") or [])),
            "conflict": bool((row.get("source_qc_snapshot") or {}).get("parse_flags")),
        },
        "models": lambda row: {
            "available": row.get("model_spread_at_issue") is not None,
            "support": (_safe_float(row.get("model_spread_at_issue")) if _safe_float(row.get("model_spread_at_issue")) is not None else 999.0) < 2.0,
            "conflict": "forecast_above_daymax_after_peak" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
        },
        "taf": lambda row: {
            "available": row.get("taf_present_at_issue") is not None,
            "support": row.get("taf_support_flag") is True,
            "conflict": row.get("taf_support_flag") is False,
        },
        "wu": lambda row: {
            "available": row.get("wu_age_at_issue") is not None,
            "support": row.get("wu_supported_flag") is True,
            "conflict": row.get("wu_supported_flag") is False or "wu_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
        },
        "pws": lambda row: {
            "available": row.get("pws_age_at_issue") is not None,
            "support": row.get("pws_supported_flag") is True,
            "conflict": row.get("pws_supported_flag") is False or "pws_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
        },
        "nearby": lambda row: {
            "available": row.get("nearby_count_at_issue") not in (None, 0),
            "support": row.get("nearby_supported_flag") is True,
            "conflict": row.get("nearby_supported_flag") is False,
        },
        "nowcast": lambda row: {
            "available": row.get("nowcast_status_at_issue") is not None,
            "support": row.get("nowcast_hit_flag") is True,
            "conflict": row.get("nowcast_false_alarm_flag") is True,
        },
    }
    for row in usable_rows:
        labels = _regime_labels(row)
        for source_name, extractor in source_extractors.items():
            source_meta = extractor(row)
            for regime_dimension, regime_value in labels.items():
                grouped[(source_name, regime_dimension, regime_value)].append(
                    {
                        **dict(row),
                        "_source_available": bool(source_meta["available"]),
                        "_source_support": bool(source_meta["support"]),
                        "_source_conflict": bool(source_meta["conflict"]),
                    }
                )
    result = []
    for (source_name, regime_dimension, regime_value), grouped_rows in sorted(grouped.items()):
        available_rows = [row for row in grouped_rows if row["_source_available"]]
        support_rows = [row for row in available_rows if row["_source_support"]]
        conflict_rows = [row for row in available_rows if row["_source_conflict"]]
        metrics = _group_metrics(grouped_rows)
        result.append(
            {
                "source_name": source_name,
                "regime_dimension": regime_dimension,
                "regime_value": regime_value,
                **metrics,
                "evidence_sample_size": len(available_rows),
                "support_rate": _rate(len(support_rows), len(available_rows)),
                "conflict_rate": _rate(len(conflict_rows), len(available_rows)),
                "availability_rate": _rate(len(available_rows), len(grouped_rows)),
            }
        )
    return result


def build_city_regime_reliability(rows: Iterable[Dict]) -> List[Dict]:
    usable_rows = _usable_rows(rows)
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in usable_rows:
        labels = _regime_labels(row)
        icao = str(row.get("icao") or "")
        for regime_dimension, regime_value in labels.items():
            grouped[(icao, regime_dimension, regime_value)].append(dict(row))
    result = []
    for (icao, regime_dimension, regime_value), grouped_rows in sorted(grouped.items()):
        metrics = _group_metrics(grouped_rows)
        stale_count = sum(
            1
            for row in grouped_rows
            if "stale_metar" in ((row.get("source_qc_snapshot") or {}).get("stale_flags") or [])
        )
        high_spread_count = sum(
            1
            for row in grouped_rows
            if (_safe_float(row.get("model_spread_at_issue")) is not None)
            and float(_safe_float(row.get("model_spread_at_issue"))) >= 2.0
        )
        result.append(
            {
                "icao": icao,
                "regime_dimension": regime_dimension,
                "regime_value": regime_value,
                **metrics,
                "stale_data_rate": _rate(stale_count, len(grouped_rows)),
                "high_spread_rate": _rate(high_spread_count, len(grouped_rows)),
            }
        )
    return result
