from __future__ import annotations

from typing import Dict, Iterable, List, Optional

from evidence.source_qc_utils import _clamp01, _safe_float


def update_verification_counters(counters: Optional[Dict], verification_row: Dict) -> Dict[str, int]:
    row = verification_row or {}
    result = dict(counters or {})
    result["rows"] = int(result.get("rows") or 0) + 1
    grade = str(row.get("verification_quality_grade") or "").upper()
    usable_for_calibration = grade in {"A", "B", "C"}
    if usable_for_calibration:
        result["usable_verification_rows"] = int(result.get("usable_verification_rows") or 0) + 1

    source_snapshot = row.get("source_qc_snapshot") or {}
    if "stale_metar" in (source_snapshot.get("stale_flags") or []):
        result["stale_metar_rows"] = int(result.get("stale_metar_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_stale_metar_rows"] = int(result.get("usable_stale_metar_rows") or 0) + 1
    if "wu_metar_divergence" in (source_snapshot.get("source_conflict_flags") or []):
        result["wu_divergence_rows"] = int(result.get("wu_divergence_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_divergence_rows"] = int(result.get("usable_wu_divergence_rows") or 0) + 1
    if "pws_metar_divergence" in (source_snapshot.get("source_conflict_flags") or []):
        result["pws_divergence_rows"] = int(result.get("pws_divergence_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_divergence_rows"] = int(result.get("usable_pws_divergence_rows") or 0) + 1
    if str(source_snapshot.get("consensus_status") or "") in {"mixed", "local_hotspot", "local_cool_bias"}:
        result["nearby_break_rows"] = int(result.get("nearby_break_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_break_rows"] = int(result.get("usable_nearby_break_rows") or 0) + 1
    if row.get("taf_support_flag") is True:
        result["taf_support_hits"] = int(result.get("taf_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_taf_support_hits"] = int(result.get("usable_taf_support_hits") or 0) + 1
    elif row.get("taf_support_flag") is False:
        result["taf_support_misses"] = int(result.get("taf_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_taf_support_misses"] = int(result.get("usable_taf_support_misses") or 0) + 1
    if row.get("nowcast_hit_flag"):
        result["nowcast_hits"] = int(result.get("nowcast_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_nowcast_hits"] = int(result.get("usable_nowcast_hits") or 0) + 1
    if row.get("nowcast_false_alarm_flag"):
        result["nowcast_false_alarms"] = int(result.get("nowcast_false_alarms") or 0) + 1
        if usable_for_calibration:
            result["usable_nowcast_false_alarms"] = int(result.get("usable_nowcast_false_alarms") or 0) + 1
    if row.get("false_upside_after_closeout_flag"):
        result["false_upside_after_closeout_rows"] = int(result.get("false_upside_after_closeout_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_false_upside_after_closeout_rows"] = int(result.get("usable_false_upside_after_closeout_rows") or 0) + 1
    if grade in {"C", "D", "F"}:
        result["weak_quality_rows"] = int(result.get("weak_quality_rows") or 0) + 1
    if grade == "D":
        result["very_weak_quality_rows"] = int(result.get("very_weak_quality_rows") or 0) + 1
    if grade == "F":
        result["unusable_quality_rows"] = int(result.get("unusable_quality_rows") or 0) + 1
    if (source_snapshot.get("parse_flags") or []):
        result["parse_failure_rows"] = int(result.get("parse_failure_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_parse_failure_rows"] = int(result.get("usable_parse_failure_rows") or 0) + 1
    if row.get("wu_supported_flag") is True:
        result["wu_support_hits"] = int(result.get("wu_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_support_hits"] = int(result.get("usable_wu_support_hits") or 0) + 1
    elif row.get("wu_supported_flag") is False:
        result["wu_support_misses"] = int(result.get("wu_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_support_misses"] = int(result.get("usable_wu_support_misses") or 0) + 1
    if row.get("pws_supported_flag") is True:
        result["pws_support_hits"] = int(result.get("pws_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_support_hits"] = int(result.get("usable_pws_support_hits") or 0) + 1
    elif row.get("pws_supported_flag") is False:
        result["pws_support_misses"] = int(result.get("pws_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_support_misses"] = int(result.get("usable_pws_support_misses") or 0) + 1
    if row.get("nearby_supported_flag") is True:
        result["nearby_support_hits"] = int(result.get("nearby_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_support_hits"] = int(result.get("usable_nearby_support_hits") or 0) + 1
    elif row.get("nearby_supported_flag") is False:
        result["nearby_support_misses"] = int(result.get("nearby_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_support_misses"] = int(result.get("usable_nearby_support_misses") or 0) + 1
    confidence_value = _safe_float(row.get("confidence_at_issue"))
    error_value = _safe_float(row.get("tmax_absolute_error"))
    if confidence_value is not None and error_value is not None:
        if confidence_value >= 75 and error_value >= 1.0:
            result["overconfidence_rows"] = int(result.get("overconfidence_rows") or 0) + 1
            if usable_for_calibration:
                result["usable_overconfidence_rows"] = int(result.get("usable_overconfidence_rows") or 0) + 1
        if confidence_value <= 55 and error_value <= 0.5:
            result["underconfidence_rows"] = int(result.get("underconfidence_rows") or 0) + 1
            if usable_for_calibration:
                result["usable_underconfidence_rows"] = int(result.get("usable_underconfidence_rows") or 0) + 1
    return result


def build_source_reliability_profile(
    *,
    stats_log: Optional[Iterable[Dict]] = None,
    source_qc_history: Optional[Iterable[Dict]] = None,
    verification_counters: Optional[Dict] = None,
) -> Dict[str, object]:
    stats_rows = [dict(row) for row in (stats_log or []) if isinstance(row, dict)]
    qc_rows = [dict(row) for row in (source_qc_history or []) if isinstance(row, dict)]
    counters = dict(verification_counters or {})

    verification_rows = [row for row in stats_rows if row.get("verification_quality_grade")]
    usable_verification_rows = [
        row
        for row in verification_rows
        if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
    ]
    verified_sample_size = len(verification_rows) if verification_rows else int(counters.get("rows") or 0)
    usable_verified_sample_size = (
        len(usable_verification_rows)
        if verification_rows
        else int(counters.get("usable_verification_rows") or 0)
    )

    sample_size = max(
        int(counters.get("rows") or 0),
        len([row for row in stats_rows if row.get("tmax_absolute_error") is not None]),
    )
    if sample_size <= 0:
        sample_size = len(stats_rows)

    def _rate(counter_key: str, *, denominator_key: str = "rows") -> Optional[float]:
        rows = int(counters.get(denominator_key) or 0)
        if rows <= 0:
            return None
        return round(float(counters.get(counter_key) or 0) / rows, 3)

    def _row_rate(rows: List[Dict], predicate) -> Optional[float]:
        if not rows:
            return None
        return round(sum(1 for row in rows if predicate(row)) / len(rows), 3)

    stale_metar_rate = _row_rate(
        usable_verification_rows,
        lambda row: "stale_metar" in ((row.get("source_qc_snapshot") or {}).get("stale_flags") or []),
    ) if usable_verification_rows else _rate("usable_stale_metar_rows", denominator_key="usable_verification_rows")
    wu_divergence_rate = _row_rate(
        usable_verification_rows,
        lambda row: "wu_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
    ) if usable_verification_rows else _rate("usable_wu_divergence_rows", denominator_key="usable_verification_rows")
    pws_divergence_rate = _row_rate(
        usable_verification_rows,
        lambda row: "pws_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
    ) if usable_verification_rows else _rate("usable_pws_divergence_rows", denominator_key="usable_verification_rows")
    nearby_break_rate = _row_rate(
        usable_verification_rows,
        lambda row: str((row.get("source_qc_snapshot") or {}).get("consensus_status") or "") in {"mixed", "local_hotspot", "local_cool_bias"},
    ) if usable_verification_rows else _rate("usable_nearby_break_rows", denominator_key="usable_verification_rows")
    false_upside_rate = _row_rate(
        usable_verification_rows,
        lambda row: bool(row.get("false_upside_after_closeout_flag")),
    ) if usable_verification_rows else _rate("usable_false_upside_after_closeout_rows", denominator_key="usable_verification_rows")
    parse_failure_rate = _row_rate(
        usable_verification_rows,
        lambda row: bool((row.get("source_qc_snapshot") or {}).get("parse_flags")),
    ) if usable_verification_rows else _rate("usable_parse_failure_rows", denominator_key="usable_verification_rows")
    weak_quality_rate = (
        round(
            sum(1 for row in verification_rows if str(row.get("verification_quality_grade") or "").upper() in {"C", "D", "F"})
            / len(verification_rows),
            3,
        )
        if verification_rows
        else _rate("weak_quality_rows")
    )
    overconfidence_rate = _row_rate(
        usable_verification_rows,
        lambda row: (_safe_float(row.get("confidence_at_issue")) or -1) >= 75 and (_safe_float(row.get("tmax_absolute_error")) or -1) >= 1.0,
    ) if usable_verification_rows else _rate("usable_overconfidence_rows", denominator_key="usable_verification_rows")
    underconfidence_rate = _row_rate(
        usable_verification_rows,
        lambda row: (_safe_float(row.get("confidence_at_issue")) or 999) <= 55 and (_safe_float(row.get("tmax_absolute_error")) or 999) <= 0.5,
    ) if usable_verification_rows else _rate("usable_underconfidence_rows", denominator_key="usable_verification_rows")

    if usable_verification_rows:
        wu_flags = [row.get("wu_supported_flag") for row in usable_verification_rows if row.get("wu_supported_flag") is not None]
        pws_flags = [row.get("pws_supported_flag") for row in usable_verification_rows if row.get("pws_supported_flag") is not None]
        taf_flags = [row.get("taf_support_flag") for row in usable_verification_rows if row.get("taf_support_flag") is not None]
        nearby_flags = [row.get("nearby_supported_flag") for row in usable_verification_rows if row.get("nearby_supported_flag") is not None]
        nowcast_rows = [row for row in usable_verification_rows if row.get("nowcast_hit_flag") is not None or row.get("nowcast_false_alarm_flag") is not None]
        wu_support_rate = None if not wu_flags else round(sum(1 for flag in wu_flags if flag) / len(wu_flags), 3)
        pws_support_rate = None if not pws_flags else round(sum(1 for flag in pws_flags if flag) / len(pws_flags), 3)
        taf_support_rate = None if not taf_flags else round(sum(1 for flag in taf_flags if flag) / len(taf_flags), 3)
        nearby_support_rate = None if not nearby_flags else round(sum(1 for flag in nearby_flags if flag) / len(nearby_flags), 3)
        nowcast_hit_rate = None if not nowcast_rows else round(sum(1 for row in nowcast_rows if row.get("nowcast_hit_flag")) / len(nowcast_rows), 3)
        nowcast_false_alarm_rate = None if not nowcast_rows else round(sum(1 for row in nowcast_rows if row.get("nowcast_false_alarm_flag")) / len(nowcast_rows), 3)
    else:
        wu_denominator = int(counters.get("usable_wu_support_hits") or 0) + int(counters.get("usable_wu_support_misses") or 0)
        wu_support_rate = None if wu_denominator <= 0 else round(int(counters.get("usable_wu_support_hits") or 0) / wu_denominator, 3)
        pws_denominator = int(counters.get("usable_pws_support_hits") or 0) + int(counters.get("usable_pws_support_misses") or 0)
        pws_support_rate = None if pws_denominator <= 0 else round(int(counters.get("usable_pws_support_hits") or 0) / pws_denominator, 3)
        taf_denominator = int(counters.get("usable_taf_support_hits") or 0) + int(counters.get("usable_taf_support_misses") or 0)
        taf_support_rate = None if taf_denominator <= 0 else round(int(counters.get("usable_taf_support_hits") or 0) / taf_denominator, 3)
        nearby_denominator = int(counters.get("usable_nearby_support_hits") or 0) + int(counters.get("usable_nearby_support_misses") or 0)
        nearby_support_rate = None if nearby_denominator <= 0 else round(int(counters.get("usable_nearby_support_hits") or 0) / nearby_denominator, 3)
        nowcast_denominator = int(counters.get("usable_verification_rows") or 0)
        nowcast_hit_rate = None if nowcast_denominator <= 0 else round(int(counters.get("usable_nowcast_hits") or 0) / nowcast_denominator, 3)
        nowcast_false_alarm_rate = None if nowcast_denominator <= 0 else round(int(counters.get("usable_nowcast_false_alarms") or 0) / nowcast_denominator, 3)

    tmax_errors = [
        _safe_float(row.get("tmax_absolute_error") if row.get("tmax_absolute_error") is not None else row.get("error"))
        for row in stats_rows
    ]
    tmax_errors = [value for value in tmax_errors if value is not None]
    avg_tmax_abs_error = None if not tmax_errors else round(sum(tmax_errors) / len(tmax_errors), 3)

    freshness_scores = [_safe_float(row.get("freshness_score")) for row in qc_rows]
    freshness_scores = [value for value in freshness_scores if value is not None]
    consistency_scores = [_safe_float(row.get("source_consistency_score")) for row in qc_rows]
    consistency_scores = [value for value in consistency_scores if value is not None]
    trust_scores = [_safe_float(row.get("observation_trust_score")) for row in qc_rows]
    trust_scores = [value for value in trust_scores if value is not None]

    reliability_score = 0.75
    if freshness_scores:
        reliability_score = (reliability_score + sum(freshness_scores) / len(freshness_scores)) / 2
    if consistency_scores:
        reliability_score = (reliability_score + sum(consistency_scores) / len(consistency_scores)) / 2
    if trust_scores:
        reliability_score = (reliability_score + sum(trust_scores) / len(trust_scores)) / 2
    if avg_tmax_abs_error is not None:
        if avg_tmax_abs_error >= 1.5:
            reliability_score -= 0.18
        elif avg_tmax_abs_error >= 1.0:
            reliability_score -= 0.10
    for rate in (stale_metar_rate, wu_divergence_rate, pws_divergence_rate, nearby_break_rate, false_upside_rate, parse_failure_rate, weak_quality_rate):
        if rate is not None:
            reliability_score -= rate * 0.20
    if taf_support_rate is not None:
        reliability_score += (taf_support_rate - 0.5) * 0.12
    if wu_support_rate is not None:
        reliability_score += (wu_support_rate - 0.5) * 0.08
    if pws_support_rate is not None:
        reliability_score += (pws_support_rate - 0.5) * 0.08
    if nearby_support_rate is not None:
        reliability_score += (nearby_support_rate - 0.5) * 0.10
    if nowcast_false_alarm_rate is not None:
        reliability_score -= nowcast_false_alarm_rate * 0.10
    if overconfidence_rate is not None:
        reliability_score -= overconfidence_rate * 0.10
    if underconfidence_rate is not None:
        reliability_score -= underconfidence_rate * 0.05
    reliability_score = _clamp01(reliability_score)

    if reliability_score >= 0.80:
        reliability_bucket = "high"
    elif reliability_score >= 0.60:
        reliability_bucket = "medium"
    else:
        reliability_bucket = "low"

    effective_sample_size = usable_verified_sample_size or sample_size
    weak_sample_flag = effective_sample_size < 5
    if effective_sample_size >= 12:
        reliability_caution = "strong"
    elif effective_sample_size >= 6:
        reliability_caution = "limited"
    elif effective_sample_size >= 1:
        reliability_caution = "weak"
    else:
        reliability_caution = "none"
    approx_rate_band_95 = None if effective_sample_size <= 0 else round(0.98 / (effective_sample_size ** 0.5), 3)

    return {
        "sample_size": sample_size,
        "verified_sample_size": verified_sample_size,
        "usable_verified_sample_size": usable_verified_sample_size,
        "stale_metar_rate": stale_metar_rate,
        "wu_metar_divergence_rate": wu_divergence_rate,
        "pws_metar_divergence_rate": pws_divergence_rate,
        "nearby_consensus_break_rate": nearby_break_rate,
        "taf_support_rate": taf_support_rate,
        "nowcast_hit_rate": nowcast_hit_rate,
        "nowcast_false_alarm_rate": nowcast_false_alarm_rate,
        "false_upside_after_closeout_rate": false_upside_rate,
        "parse_failure_rate": parse_failure_rate,
        "wu_support_rate": wu_support_rate,
        "pws_support_rate": pws_support_rate,
        "nearby_support_rate": nearby_support_rate,
        "weak_quality_rate": weak_quality_rate,
        "overconfidence_rate": overconfidence_rate,
        "underconfidence_rate": underconfidence_rate,
        "avg_tmax_abs_error": avg_tmax_abs_error,
        "reliability_score": reliability_score,
        "reliability_bucket": reliability_bucket,
        "weak_sample_flag": weak_sample_flag,
        "reliability_caution": reliability_caution,
        "approx_rate_band_95": approx_rate_band_95,
    }
