"""Source context repair detail helpers for weather-brain drilldown.

Pure helpers extracted from the runner-facing source reliability board. They
classify already-computed context into operator-facing repair details only; they
do not read/write files or change paper permissions, Telegram readiness, live
gates, or source policy.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def post_peak_closeout_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    """Explain which post-peak closeout evidence is missing."""

    split_decision = str(detail.get("observed_source_split_decision") or "")
    split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    exact_sources = {str(item) for item in detail.get("observed_source_exact_match_sources") or []}
    metar_age = _safe_float(detail.get("metar_age_min"))
    fastest_age = _safe_float(detail.get("freshest_age_min"))
    nearby_support = _safe_float(detail.get("nearby_support_rate"))
    day_state = str(detail.get("day_state") or "").lower()
    phase = str(detail.get("temperature_phase") or "").lower()

    tags: list[str] = []
    if split_decision == "observed_sources_coherent_but_miss_truth":
        tags.append("observed_sources_lag_daymax")
    if exact_sources or {"metar_matches_actual_bucket", "wu_matches_actual_bucket", "pws_matches_actual_bucket"} & split_tags:
        tags.append("observed_sources_match_closeout_bucket")
    if {"metar_matches_daymax", "wu_matches_daymax", "pws_matches_daymax"} & split_tags:
        tags.append("observed_sources_match_daymax")
    if metar_age is not None and metar_age > 20:
        tags.append("primary_metar_stale_for_closeout")
    if fastest_age is not None and fastest_age <= 10:
        tags.append("fresh_observed_support")
    if nearby_support is not None and nearby_support < 0.7:
        tags.append("weak_nearby_support")
    if day_state in {"peak_locked", "neutral"} or phase == "past_peak":
        tags.append("post_peak_regime")

    if "observed_sources_lag_daymax" in tags:
        repair_class = "observed_trace_lags_daymax_closeout"
        next_step = "replay observed trace against official daymax/actual bucket before treating post-peak edge as clean"
    elif {"observed_sources_match_closeout_bucket", "observed_sources_match_daymax"} <= set(tags):
        repair_class = "clean_observed_closeout_wait"
        next_step = "wait for current official closeout; no source repair before closeout result"
    elif "weak_nearby_support" in tags or "primary_metar_stale_for_closeout" in tags:
        repair_class = "refresh_support_before_post_peak_closeout"
        next_step = "refresh observed/nearby support, then replay post-peak forecast against closeout bucket"
    else:
        repair_class = "post_peak_closeout_replay"
        next_step = "replay post-peak forecast against official observed bucket before promotion review"

    return {
        "post_peak_closeout_repair_class": repair_class,
        "post_peak_closeout_repair_tags": tags or ["post_peak_closeout_replay"],
        "next_post_peak_closeout_repair_step": next_step,
    }


def taf_conflict_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    """Explain whether TAF conflict is a source issue, regime wait, or closeout lag."""

    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    issues = {str(item).lower() for item in detail.get("issues") or []}
    split_decision = str(detail.get("observed_source_split_decision") or "")
    split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    trust = _safe_float(detail.get("observation_trust_score"))
    consistency = _safe_float(detail.get("source_consistency_score"))
    metar_age = _safe_float(detail.get("metar_age_min"))
    fastest_age = _safe_float(detail.get("freshest_age_min"))
    day_max_time = str(detail.get("day_max_time_local") or "")
    day_state = str(detail.get("day_state") or "").lower()
    phase = str(detail.get("temperature_phase") or "").lower()

    tags: list[str] = []
    if detail.get("actual_bucket") in (None, "") or detail.get("actual_bucket_scanned") is False:
        tags.append("missing_actual_bucket")
    if "closeout_mode" in flags or "forecast_above_daymax_after_peak" in flags:
        tags.append("post_peak_closeout_context")
    if split_decision == "observed_sources_coherent_but_miss_truth":
        tags.append("observed_sources_lag_daymax")
    if "low_observation_trust" in split_tags or (trust is not None and trust < 0.5):
        tags.append("low_observation_trust")
    if consistency is not None and consistency < 0.6:
        tags.append("low_source_consistency")
    if metar_age is not None and metar_age > 20:
        tags.append("primary_metar_stale")
    if fastest_age is not None and fastest_age <= 10:
        tags.append("fresh_backup_or_observed_support")
    if day_max_time.startswith(("00:", "01:", "02:")) or phase in {"pre_sunrise", "morning_build"}:
        tags.append("early_or_nocturnal_regime")
    if day_state in {"peak_locked", "neutral"} or phase == "past_peak":
        tags.append("post_peak_regime")
    if "weak_source_grade_d_obs_support_advisory" in issues:
        tags.append("weak_source_grade_d_support")

    tag_set = set(tags)
    if "missing_actual_bucket" in tag_set:
        repair_class = "wait_actual_bucket_before_taf_reconcile"
        next_step = "wait for usable actual bucket, then reconcile TAF against observed heating path"
    elif {"post_peak_closeout_context", "observed_sources_lag_daymax"} <= tag_set:
        repair_class = "taf_post_peak_daymax_lag_replay"
        next_step = "replay TAF/observed path against post-peak daymax closeout before promotion review"
    elif {"early_or_nocturnal_regime", "low_observation_trust"} <= tag_set:
        repair_class = "taf_low_trust_regime_replay"
        next_step = "wait for stronger daytime observed trust, then reconcile TAF vs heating path"
    elif "primary_metar_stale" in tag_set and "fresh_backup_or_observed_support" in tag_set:
        repair_class = "taf_reconcile_with_stale_primary_deweighted"
        next_step = "compare TAF against fresh WU/PWS support while keeping stale METAR deweighted"
    elif "low_observation_trust" in tag_set or "low_source_consistency" in tag_set:
        repair_class = "refresh_observed_support_before_taf_reconcile"
        next_step = "refresh observed support, then reconcile TAF against active bucket path"
    else:
        repair_class = "taf_vs_observed_reconcile"
        next_step = "reconcile TAF forecast context against observed heating path and active bucket"

    return {
        "taf_conflict_repair_class": repair_class,
        "taf_conflict_repair_tags": tags or ["taf_vs_observed_reconcile"],
        "next_taf_conflict_repair_step": next_step,
    }


def preview_policy_detail(detail: Mapping[str, Any]) -> dict[str, str]:
    reason = str(detail.get("preview_blocking_reason") or "").lower()
    gates = str(detail.get("preview_blocking_gates") or "").lower()
    text = f"{gates} {reason}".strip()
    if not text:
        return {
            "preview_policy_class": "no_preview_gate_context",
            "next_preview_policy_step": "no preview policy action; continue source/root-cause drilldown",
        }
    if "base_config_error" in text or "base/config/data contract" in text:
        return {
            "preview_policy_class": "base_config_error",
            "next_preview_policy_step": "repair hourly/daily archive and forecast-error-memory contract before source or strict-review promotion",
        }
    if "nightly policy rows are missing" in text or "policy_missing" in text:
        return {
            "preview_policy_class": "policy_coverage_missing",
            "next_preview_policy_step": "restore policy/maturity coverage before judging this as source-ready",
        }
    if "shadow-only mode" in text or "shadow_only_policy" in text:
        return {
            "preview_policy_class": "shadow_only_policy",
            "next_preview_policy_step": "keep shadow-only until current policy/evidence allows strict-review promotion",
        }
    if "forward snapshot" in text or "forward_collection_required" in text:
        return {
            "preview_policy_class": "forward_collection_required",
            "next_preview_policy_step": "collect required forward snapshot days before promotion review",
        }
    if "closeout review" in text or "closeout_review_required" in text:
        return {
            "preview_policy_class": "closeout_review_required",
            "next_preview_policy_step": "finish settlement/source closeout review before promotion",
        }
    if "support-only" in text or "support_only_policy" in text:
        return {
            "preview_policy_class": "support_only_policy",
            "next_preview_policy_step": "keep as supporting context; do not promote as trading base",
        }
    if "weak edge" in text or "weak_edge_review_required" in text:
        return {
            "preview_policy_class": "weak_edge_review_required",
            "next_preview_policy_step": "collect stronger closed evidence before strict-review promotion",
        }
    if "promotion review" in text or "promotion_review_required" in text:
        return {
            "preview_policy_class": "promotion_review_required",
            "next_preview_policy_step": "manual promotion review is needed before preview readiness",
        }
    if "no yes/no action signal" in text or "no_current_action_signal" in text:
        return {
            "preview_policy_class": "no_current_action_signal",
            "next_preview_policy_step": "wait for a current actionable YES/NO signal; do not repair source first",
        }
    return {
        "preview_policy_class": "other_preview_policy_block",
        "next_preview_policy_step": "inspect preview gate row before source or Telegram promotion",
    }
