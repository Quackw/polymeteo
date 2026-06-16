"""Resolution classifier for weather-brain source reliability drilldown.

Pure helper extracted from the large runner-facing source reliability board.
It classifies the next evidence gate without changing source policy, Telegram,
paper, live, or risk behavior.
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


def resolution_detail(*, root_cause_name: str, detail: Mapping[str, Any]) -> dict[str, Any]:
    """Classify whether a blocker is data/source repair, timing wait, or replay.

    This is deliberately read-only. It gives the operator a narrower next gate
    without weakening source policy or promotion gates.
    """
    sample_size = _safe_float(detail.get("source_reliability_sample_size"), 0.0) or 0.0
    pws_support = _safe_float(detail.get("pws_support_rate"))
    pws_divergence = _safe_float(detail.get("pws_metar_divergence_rate"))
    pws_delta = _safe_float(detail.get("pws_metar_delta_c"))
    nowcast_class = str(detail.get("nowcast_repair_class") or "")
    preview_class = str(detail.get("preview_policy_class") or "")
    observed_split_class = str(detail.get("observed_source_split_class") or "")
    observed_split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    durable_decision = str(detail.get("observed_source_durable_decision") or "")
    durable_preferred_source = str(detail.get("observed_source_durable_preferred_source") or "")
    observed_preferred_source = str(detail.get("observed_source_preferred_source") or "")
    durable_deweight_candidates = {
        str(item).lower()
        for item in detail.get("observed_source_durable_deweight_candidates") or []
    }
    durable_rows_to_resolution = _safe_float(detail.get("observed_source_split_durable_rows_to_resolution"), 1.0)
    durable_review_ready = durable_decision in {
        "preferred_source_candidate_review_only",
        "closest_source_candidate_review_only",
    }

    if root_cause_name == "intraday_pending_bucket":
        return {
            "resolution_class": "truth_bucket_wait",
            "next_evidence_gate": "wait_for_first_usable_intraday_bucket_then_rescore",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_conditional_not_tg",
            "minimum_evidence_target": "first usable actual bucket plus fresh timing and real price",
        }
    if root_cause_name == "late_context_conflict":
        return {
            "resolution_class": "timing_wait",
            "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_fresh_entry_window_context",
            "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
        }
    if root_cause_name == "taf_missing":
        return {
            "resolution_class": "source_context_missing",
            "next_evidence_gate": "restore_taf_or_record_explicit_multisource_bypass",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_taf_context_or_bypass_is_proven",
            "minimum_evidence_target": "TAF context or documented city-level bypass with fresh observed support",
        }
    if root_cause_name == "taf_context_bypass_recorded":
        return {
            "resolution_class": "source_context_bypass_recorded",
            "next_evidence_gate": "collect_forward_hko_settlement_samples_and_keep_airport_support_deweighted",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_shadow_or_review_only_until_forward_evidence_confirms_bypass",
            "minimum_evidence_target": "documented HKO settlement-source samples showing support-only TAF absence does not distort bucket truth",
        }
    if root_cause_name == "taf_conflict":
        durable_rows_to_resolution = _safe_float(detail.get("observed_source_split_durable_rows_to_resolution"), 1.0)
        observed_preferred_source = str(detail.get("observed_source_preferred_source") or "")
        split_decision = str(detail.get("observed_source_split_decision") or "")
        durable_source_matches_current = (
            bool(durable_preferred_source)
            and bool(observed_preferred_source)
            and durable_preferred_source == observed_preferred_source
            and (durable_rows_to_resolution or 0.0) <= 0
        )
        coherent_current_snapshot = split_decision in {
            "multiple_observed_sources_match_truth",
            "observed_sources_coherent_but_miss_truth",
        }
        if durable_review_ready and (durable_source_matches_current or coherent_current_snapshot):
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support and matches the current TAF-vs-observed split; "
                    "review source preference without TG/live promotion"
                ),
            }
        if observed_split_class in {
            "primary_metar_cold_backup_supports_daymax",
            "primary_metar_vs_backup_split",
            "backup_sources_disagree",
            "observed_sources_split",
            "observed_sources_coherent_low_trust",
        } or observed_split_tags & {
            "low_observation_trust",
            "low_source_consistency",
            "backup_sources_disagree",
            "primary_metar_cold_vs_backups",
            "primary_metar_warm_vs_backups",
            "primary_metar_split_vs_one_backup",
        }:
            return {
                "resolution_class": "observed_source_split_replay_required",
                "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_hard_or_suppressed_until_observed_source_split_is_resolved",
                "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before TAF promotion review",
            }
        return {
            "resolution_class": "source_context_conflict",
            "next_evidence_gate": "reconcile_taf_vs_observed_heating_path",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_conflict_resolved",
            "minimum_evidence_target": "TAF and observed heating path agree on active bucket",
        }
    if root_cause_name == "observed_source_preference_conflict":
        if durable_review_ready:
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support; review/deweight source policy without TG/live promotion"
                ),
            }
        return {
            "resolution_class": "observed_source_split_replay_required",
            "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_or_suppressed_until_observed_source_split_is_resolved",
            "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review",
        }
    if root_cause_name == "taf_observed_source_divergence":
        durable_source_matches_current = (
            bool(durable_preferred_source)
            and bool(observed_preferred_source)
            and durable_preferred_source == observed_preferred_source
            and bool(durable_deweight_candidates)
            and (durable_rows_to_resolution or 0.0) <= 0
        )
        if durable_review_ready and durable_source_matches_current:
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support and matches the current TAF-vs-observed split; "
                    "review source preference without TG/live promotion"
                ),
            }
        return {
            "resolution_class": "multi_source_replay_required",
            "next_evidence_gate": "reconcile_taf_metar_wu_pws_against_active_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_multi_source_divergence_clears",
            "minimum_evidence_target": "TAF, METAR/WU/PWS, and active bucket agree or noisy source is explicitly deweighted by replay",
        }
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        return {
            "resolution_class": "nocturnal_daymax_replay_required",
            "next_evidence_gate": "replay_daytime_heating_vs_overnight_daymax",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_nocturnal_daymax_replay_clears",
            "minimum_evidence_target": "daytime heating path, TAF/nowcast, and active bucket agree after overnight daymax replay",
        }
    if root_cause_name == "pws_metar_local_hotspot_conflict":
        durable_metar_hotspot_review_ready = (
            durable_review_ready
            and durable_preferred_source == "metar"
            and observed_preferred_source == "metar"
            and "pws" in durable_deweight_candidates
            and (durable_rows_to_resolution or 0.0) <= 0
        )
        if durable_metar_hotspot_review_ready:
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    "metar has durable observed-source support and PWS is a durable deweight candidate; "
                    "review source preference without TG/live promotion"
                ),
            }
        severe_divergence = (
            (pws_delta is not None and abs(pws_delta) >= 2.0)
            or (pws_divergence is not None and pws_divergence >= 0.5)
        )
        weak_support = pws_support is None or pws_support < 0.5 or sample_size < 10
        if severe_divergence and weak_support:
            return {
                "resolution_class": "source_split_validation_required",
                "next_evidence_gate": "collect_pws_metar_support_sample_or_deweight_local_hotspot_source",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_hard_until_source_split_is_validated",
                "minimum_evidence_target": "at least 10 source-split samples or explicit PWS deweight rule with replay",
            }
        return {
            "resolution_class": "source_split_replay_required",
            "next_evidence_gate": "replay_pws_metar_delta_against_observed_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_until_replay_clears_bucket_risk",
            "minimum_evidence_target": "source split replay proves PWS or METAR tracks bucket truth",
        }
    if root_cause_name == "nowcast_conflict":
        observed_preferred_source = str(detail.get("observed_source_preferred_source") or "")
        durable_rows_to_resolution = _safe_float(detail.get("observed_source_split_durable_rows_to_resolution"), 1.0)
        durable_source_matches_current = (
            bool(durable_preferred_source)
            and bool(observed_preferred_source)
            and durable_preferred_source == observed_preferred_source
            and (durable_rows_to_resolution or 0.0) <= 0
        )
        if durable_review_ready and durable_source_matches_current:
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support and matches the current observed-source split; review source preference without TG/live promotion"
                ),
            }
        if observed_split_class in {
            "primary_metar_cold_backup_supports_daymax",
            "primary_metar_vs_backup_split",
            "backup_sources_disagree",
            "observed_sources_split",
            "observed_sources_coherent_low_trust",
        } or observed_split_tags & {
            "low_observation_trust",
            "low_source_consistency",
            "backup_sources_disagree",
            "primary_metar_cold_vs_backups",
            "primary_metar_warm_vs_backups",
            "primary_metar_split_vs_one_backup",
        }:
            return {
                "resolution_class": "observed_source_split_replay_required",
                "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_hard_or_suppressed_until_observed_source_split_is_resolved",
                "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review",
            }
        if nowcast_class == "repair_observed_support_before_nowcast_judgment":
            return {
                "resolution_class": "observed_support_refresh_required",
                "next_evidence_gate": "refresh_observed_trace_then_rescore_nowcast",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_conditional_or_suppressed_until_observed_support_is_fresh",
                "minimum_evidence_target": "fresh observed trace plus nowcast agreement or explicit nowcast downgrade",
            }
        if nowcast_class in {"shadow_policy_nowcast_review", "repair_policy_rows_before_nowcast_promotion"} or preview_class in {
            "shadow_only_policy",
            "policy_coverage_missing",
        }:
            return {
                "resolution_class": "policy_or_shadow_wait",
                "next_evidence_gate": "restore_policy_coverage_before_nowcast_promotion",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_shadow_or_review_only",
                "minimum_evidence_target": "policy coverage plus replayed nowcast/observed agreement",
            }
        return {
            "resolution_class": "nowcast_replay_required",
            "next_evidence_gate": "compare_nowcast_metar_wu_observed_trace_for_local_window",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_nowcast_replay_clears",
            "minimum_evidence_target": "nowcast replay agrees with observed heating path and active bucket",
        }
    if root_cause_name == "post_peak_forecast_above_daymax_conflict":
        return {
            "resolution_class": "post_peak_closeout_replay_required",
            "next_evidence_gate": "replay_post_peak_forecast_against_official_observed_bucket",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_review_only_until_closeout_replay_clears",
            "minimum_evidence_target": "settlement/source closeout proves forecast-above-daymax is safe or downgraded",
        }
    if root_cause_name in {"settlement_mismatch", "settlement_event_missing"}:
        return {
            "resolution_class": "settlement_repair_required",
            "next_evidence_gate": "verify_official_market_settlement_source",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "block_scoring_and_promotion_until_settlement_verified",
            "minimum_evidence_target": "official market truth source is matched city-by-city",
        }
    if durable_review_ready:
        source_label = durable_preferred_source or "closest observed source"
        return {
            "resolution_class": "source_preference_review_ready",
            "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
            "minimum_evidence_target": (
                f"{source_label} has durable observed-source support; review/deweight source policy without TG/live promotion"
            ),
        }
    return {
        "resolution_class": "source_truth_sample_required",
        "next_evidence_gate": "collect_more_source_truth_or_reclassify_specific_root_cause",
        "auto_unblock_allowed": False,
        "safe_policy_effect": "keep_conditional_until_sample_grows",
        "minimum_evidence_target": "larger source truth sample with stable hit-rate and no source/P0/P1",
    }
