"""Source-response classification flag sets.

These constants are read-only classification data used by the source response
integrity audit. They do not perform IO, change gates, send Telegram messages,
or mutate runtime state.
"""

from __future__ import annotations

HARD_SOURCE_CONFLICT_FLAGS = {
    "source_conflict",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "taf_conflict",
}

HARD_GRADE_PRESSURE_FLAGS = HARD_SOURCE_CONFLICT_FLAGS | {
    "wu_metar_divergence",
    "pws_metar_divergence",
    "consensus_mixed",
    "consensus_local_hotspot",
    "consensus_local_cool_bias",
    "stale_metar",
    "metar_age_unknown",
    "metar_temp_missing",
}

FORECAST_ABOVE_HARD_BLOCKER_FLAGS = {
    "source_conflict",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "taf_conflict",
    "stale_metar",
    "metar_age_unknown",
}

SUPPORT_ONLY_NOWCAST_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
}

LATE_CONTEXT_LOCAL_HOTSPOT_FLAGS = {
    "closeout_mode",
    "consensus_local_bias_detected",
    "consensus_local_hotspot",
    "consensus_sparse_support",
    "nowcast_conflict",
    "pws_metar_divergence",
}

LATE_CONTEXT_PWS_METAR_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_mixed",
    "consensus_mixed_support",
    "nearby_all_stale",
    "nearby_partly_stale",
    "pws_duplicate",
    "pws_metar_divergence",
}

SUPPORTED_PWS_NOWCAST_ADVISORY_FLAGS = {
    "consensus_mixed",
    "consensus_mixed_support",
    "consensus_wide_consensus_spread",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "pws_duplicate",
    "pws_metar_divergence",
}

LATE_CONTEXT_WU_PRIMARY_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

METAR_WU_SUPPORT_DIVERGENCE_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
}

WU_PRIMARY_TAF_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
}

WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_missing",
    "wu_metar_soft_divergence",
}

LATE_CONTEXT_METAR_WU_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

LATE_CONTEXT_WU_METAR_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

SOFT_WU_METAR_SUPPORT_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
    "wu_metar_soft_divergence",
}

CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
}

LATE_CONTEXT_CLEAN_METAR_WU_TAF_NOWCAST_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "taf_conflict",
    "wu_metar_divergence",
}
