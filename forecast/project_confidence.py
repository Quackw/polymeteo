from typing import Optional


CITY_HIGH_SPREAD_PENALTY = {
    "EFHK": 4,
    "RJTT": 4,
    "RKPK": 4,
    "UUWW": 2,
    "ZSPD": 2,
    "ZSQD": 3,
    "EDDM": 2,
}


def apply_source_quality_confidence_adjustment(
    base_confidence: int,
    *,
    source_qc: Optional[dict] = None,
    source_reliability: Optional[dict] = None,
    city_code: Optional[str] = None,
    regime: Optional[str] = None,
    verified_support: Optional[dict] = None,
) -> int:
    score = int(base_confidence)
    source_qc = source_qc or {}
    source_reliability = source_reliability or {}
    verified_support = verified_support or {}
    adjustment = 0
    weak_sample_flag = bool(source_reliability.get("weak_sample_flag"))
    usable_verified_sample_size = source_reliability.get("usable_verified_sample_size")
    try:
        usable_verified_sample_size = None if usable_verified_sample_size is None else int(usable_verified_sample_size)
    except (TypeError, ValueError):
        usable_verified_sample_size = None
    allow_positive_verified_uplift = not weak_sample_flag and (usable_verified_sample_size is None or usable_verified_sample_size >= 5)

    quality_grade = str(source_qc.get("source_quality_grade") or "").upper()
    if quality_grade == "D":
        adjustment -= 8
    elif quality_grade == "C":
        adjustment -= 4
    elif quality_grade == "A":
        adjustment += 2

    if source_qc.get("forecast_semantic_stale_flag"):
        adjustment -= 4
    if source_qc.get("day_boundary_risk_flag"):
        adjustment -= 2
    if source_qc.get("metar_duplicate_flag"):
        adjustment -= 3
    if source_qc.get("wu_duplicate_flag") or source_qc.get("pws_duplicate_flag"):
        adjustment -= 2
    if source_qc.get("nearby_sparse_flag"):
        adjustment -= 2
    if source_qc.get("nearby_cluster_bias_flag"):
        adjustment -= 2
    if not source_qc.get("taf_window_alignment_flag") and source_qc.get("taf_present"):
        adjustment -= 2

    model_spread = source_qc.get("model_spread")
    try:
        model_spread = None if model_spread is None else float(model_spread)
    except (TypeError, ValueError):
        model_spread = None
    if model_spread is not None and model_spread >= 2.0:
        adjustment -= CITY_HIGH_SPREAD_PENALTY.get(str(city_code or ""), 2)

    reliability_score = source_reliability.get("reliability_score")
    try:
        reliability_score = None if reliability_score is None else float(reliability_score)
    except (TypeError, ValueError):
        reliability_score = None
    if reliability_score is not None:
        if reliability_score < 0.40:
            adjustment -= 4
        elif reliability_score < 0.55:
            adjustment -= 2
        elif reliability_score >= 0.85 and allow_positive_verified_uplift:
            adjustment += 2

    taf_support_rate = source_reliability.get("taf_support_rate")
    try:
        taf_support_rate = None if taf_support_rate is None else float(taf_support_rate)
    except (TypeError, ValueError):
        taf_support_rate = None
    if taf_support_rate is not None and taf_support_rate < 0.45:
        adjustment -= 3

    wu_support_rate = source_reliability.get("wu_support_rate")
    try:
        wu_support_rate = None if wu_support_rate is None else float(wu_support_rate)
    except (TypeError, ValueError):
        wu_support_rate = None
    if wu_support_rate is not None and wu_support_rate >= 0.75 and allow_positive_verified_uplift:
        adjustment += 2

    pws_support_rate = source_reliability.get("pws_support_rate")
    try:
        pws_support_rate = None if pws_support_rate is None else float(pws_support_rate)
    except (TypeError, ValueError):
        pws_support_rate = None
    if pws_support_rate is not None and pws_support_rate >= 0.75 and allow_positive_verified_uplift:
        adjustment += 2

    nearby_support_rate = source_reliability.get("nearby_support_rate")
    try:
        nearby_support_rate = None if nearby_support_rate is None else float(nearby_support_rate)
    except (TypeError, ValueError):
        nearby_support_rate = None
    if nearby_support_rate is not None:
        if nearby_support_rate >= 0.75 and allow_positive_verified_uplift:
            adjustment += 2
        elif nearby_support_rate < 0.40:
            adjustment -= 2

    nowcast_hit_rate = source_reliability.get("nowcast_hit_rate")
    try:
        nowcast_hit_rate = None if nowcast_hit_rate is None else float(nowcast_hit_rate)
    except (TypeError, ValueError):
        nowcast_hit_rate = None
    if regime in {"before_peak", "near_peak", "afternoon_build"} and nowcast_hit_rate is not None:
        if nowcast_hit_rate >= 0.70 and allow_positive_verified_uplift:
            adjustment += 1
        elif nowcast_hit_rate < 0.35:
            adjustment -= 1

    if regime in {"closing_day", "past_peak"} and source_qc.get("forecast_semantic_stale_flag"):
        adjustment -= 2

    if verified_support.get("taf_support_flag") is True and allow_positive_verified_uplift:
        adjustment += 1
    if verified_support.get("wu_supported_flag") is True and allow_positive_verified_uplift:
        adjustment += 1
    if verified_support.get("pws_supported_flag") is True and allow_positive_verified_uplift:
        adjustment += 1
    if verified_support.get("nearby_supported_flag") is True and allow_positive_verified_uplift:
        adjustment += 1
        if regime in {"closing_day", "past_peak"} and quality_grade in {"A", "B"} and not source_qc.get("forecast_semantic_stale_flag"):
            adjustment += 1

    if weak_sample_flag and score <= 60 and adjustment < 0:
        adjustment += 1

    adjustment = max(-12, min(8, adjustment))
    return max(5, min(99, int(round(score + adjustment))))


def compute_forecast_confidence(
    model_spread: Optional[float],
    factors: dict,
    metar_age_min: Optional[int],
    has_metar: bool,
    source_qc: Optional[dict] = None,
    source_reliability: Optional[dict] = None,
    city_code: Optional[str] = None,
    regime: Optional[str] = None,
) -> int:
    score = 78
    source_qc = source_qc or {}
    source_reliability = source_reliability or {}

    if model_spread is None:
        score -= 8
    else:
        if model_spread < 0.8:
            score += 10
        elif model_spread < 1.5:
            score += 2
        elif model_spread < 2.5:
            score -= 10
        else:
            score -= 22

    if factors.get("past_peak"):
        score += 12
    elif factors.get("peak_locked"):
        score += 8

    if factors.get("use_taf_tx"):
        score += 6
    elif factors.get("taf_rejected"):
        score -= 4

    if not has_metar:
        score -= 28
    elif metar_age_min is None:
        score -= 10
    elif metar_age_min <= 10:
        score += 6
    elif metar_age_min <= 30:
        score += 2
    elif metar_age_min > 60:
        score -= 18
    elif metar_age_min > 45:
        score -= 10

    if factors.get("ts_penalty", 0) < 0:
        score -= 18
    if factors.get("rain_penalty", 0) <= -1.5:
        score -= 10
    elif factors.get("rain_penalty", 0) < -0.5:
        score -= 5

    if factors.get("visibility_penalty", 0) < -0.5:
        score -= 8

    if factors.get("has_inversion"):
        score -= 6

    if abs(factors.get("bl_correction", 0.0)) >= 0.25:
        score -= 3

    bias = abs(factors.get("bias", 0.0) or 0.0)
    if bias >= 2.0:
        score -= 10
    elif bias >= 1.0:
        score -= 5

    freshness_score = source_qc.get("freshness_score")
    if freshness_score is not None:
        freshness_score = float(freshness_score)
        if freshness_score < 0.35:
            score -= 14
        elif freshness_score < 0.55:
            score -= 8
        elif freshness_score >= 0.85:
            score += 3

    consistency_score = source_qc.get("source_consistency_score")
    if consistency_score is not None:
        consistency_score = float(consistency_score)
        if consistency_score < 0.40:
            score -= 12
        elif consistency_score < 0.60:
            score -= 6

    observation_trust = source_qc.get("observation_trust_score")
    if observation_trust is not None:
        observation_trust = float(observation_trust)
        if observation_trust < 0.45:
            score -= 10
        elif observation_trust < 0.65:
            score -= 4

    conflict_flags = set(source_qc.get("source_conflict_flags") or [])
    if "wu_metar_divergence" in conflict_flags or "pws_metar_divergence" in conflict_flags:
        score -= 6
    if "forecast_above_daymax_after_peak" in conflict_flags:
        score -= 8

    stale_flags = set(source_qc.get("stale_flags") or [])
    if "stale_metar" in stale_flags:
        score -= 8
    if "forecast_stale" in stale_flags or "model_cycle_stale" in stale_flags:
        score -= 5

    parse_flags = set(source_qc.get("parse_flags") or [])
    if parse_flags:
        score -= min(10, len(parse_flags) * 3)

    reliability_score = source_reliability.get("reliability_score")
    if reliability_score is not None:
        reliability_score = float(reliability_score)
        if reliability_score >= 0.80:
            score += 4
        elif reliability_score < 0.45:
            score -= 8
        elif reliability_score < 0.60:
            score -= 4

    base_score = max(5, min(99, int(round(score))))
    return apply_source_quality_confidence_adjustment(
        base_score,
        source_qc=source_qc,
        source_reliability=source_reliability,
        city_code=city_code,
        regime=regime,
    )
