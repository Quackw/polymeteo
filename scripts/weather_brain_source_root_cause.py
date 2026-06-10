"""Root-cause classifier for weather-brain source reliability drilldown.

This module is pure and side-effect free. It keeps source-root-cause routing
testable outside the large runner-facing drilldown board.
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


def _listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def root_cause(
    *,
    source_row: Mapping[str, Any],
    response_row: Mapping[str, Any],
    conflict_row: Mapping[str, Any],
    source_truth_row: Mapping[str, Any],
    settlement_status: str,
    settlement_issues: list[str],
    source_registry_row: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    evidence_tokens = (
        _listify(source_row.get("issues"))
        + _listify(source_row.get("source_flags"))
        + _listify(response_row.get("issues"))
        + _listify(response_row.get("source_flags"))
        + _listify(conflict_row.get("issues"))
        + _listify(conflict_row.get("source_flags"))
        + settlement_issues
    )
    token_set = {str(token).strip().lower() for token in evidence_tokens if str(token).strip()}
    text = "|".join(sorted(token_set)).lower()
    conflict_class = str(source_row.get("source_conflict_class") or conflict_row.get("conflict_class") or "").lower()
    age = _safe_float(
        source_row.get("freshest_age_min")
        or response_row.get("fastest_obs_age_min")
        or response_row.get("metar_age_min")
    )
    day_max_time = str(response_row.get("day_max_time_local") or "")
    thermal_movement = str(response_row.get("thermal_movement") or "").lower()
    temperature_phase = str(response_row.get("temperature_phase") or "").lower()
    day_state = str(response_row.get("day_state") or "").lower()
    nocturnal_daymax_context = (
        day_max_time.startswith(("00:", "01:", "02:"))
        and temperature_phase in {"morning_build", "pre_sunrise", "building"}
        and day_state in {"building", "pre_sunrise", "preheat", "accelerating", "stalling"}
        and thermal_movement == "post_peak_or_stalling"
        and response_row.get("actual_bucket") not in (None, "")
        and response_row.get("actual_bucket_scanned") is not False
    )
    if settlement_status in {"settlement_mismatch", "settlement_event_missing"}:
        return settlement_status, "verify official market source before candidate promotion"
    if "actual_bucket_pending_intraday" in text or "weak_source_grade_d_intraday_pending" in text:
        return "intraday_pending_bucket", "wait for first usable intraday bucket before source promotion"
    if (
        nocturnal_daymax_context
        and "taf_conflict" in text
        and "nowcast_conflict" in text
    ):
        return (
            "nocturnal_daymax_taf_nowcast_conflict",
            "replay daytime heating against overnight daymax before source promotion",
        )
    if "taf_conflict" in text and ("wu_metar_divergence" in text or "pws_metar_divergence" in text):
        return (
            "taf_observed_source_divergence",
            "resolve TAF and observed-source divergence against active bucket truth before promotion",
        )
    if "pws_metar_divergence" in text and (
        "consensus_local_hotspot" in text or "consensus_local_bias_detected" in text
    ):
        return (
            "pws_metar_local_hotspot_conflict",
            "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion",
        )
    if "taf_conflict" in text or "taf_conflict_advisory" in text:
        return "taf_conflict", "resolve TAF vs observed heating path before bucket judgment"
    taf_policy = str((source_registry_row or {}).get("taf_context_policy") or "").lower()
    if "taf_missing" in text and taf_policy in {"support_only_optional", "settlement_source_bypass"}:
        return (
            "taf_context_bypass_recorded",
            "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
        )
    if "taf_missing" in text:
        return "taf_missing", "restore or confirm missing TAF context before strong candidate promotion"
    if "late_context_conflict_advisory" in text or conflict_class == "late_context_conflict_watch":
        return "late_context_conflict", "wait for fresh in-window context or repair stale observed support before promotion"
    observed_divergence_tokens = {
        "wu_metar_divergence",
        "pws_metar_divergence",
        "wu_metar_soft_divergence",
        "pws_metar_soft_divergence",
    }
    if observed_divergence_tokens & token_set and "nowcast_conflict" not in text and "nowcast_conflict_advisory" not in text:
        return (
            "observed_source_preference_conflict",
            "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
        )
    if "nowcast_conflict_advisory" in text or conflict_class == "advisory_nowcast_conflict":
        return "nowcast_conflict", "resolve nowcast vs observed heating path before Telegram readiness"
    if "nowcast_conflict" in text:
        return "nowcast_conflict", "resolve nowcast vs observed heating path before Telegram readiness"
    if "forecast_above_daymax_after_peak" in text and "closeout_mode" in text:
        return (
            "post_peak_forecast_above_daymax_conflict",
            "reconcile post-peak forecast-above-daymax conflict before strict-review promotion",
        )
    if conflict_class == "hard_source_conflict" or "source_conflict" in text or "nowcast_conflict" in text:
        return "source_conflict", "repair or clear source conflict before Telegram readiness"
    parser_tokens = {
        "parser_issue",
        "parser_error",
        "parse_error",
        "schema_parse_error",
        "malformed",
        "malformed_row",
        "malformed_payload",
    }
    if parser_tokens & token_set or any(
        token.startswith(("parser_", "parse_error", "malformed_")) for token in token_set
    ):
        return "parser_issue", "repair parser/schema normalization and rerun source audit"
    if "fallback" in text:
        return "fallback_dependency", "measure fallback frequency and keep source conditional"
    stale_tokens = {
        "actual_stream_stale",
        "city_qc_stale_over_90m",
        "forecast_stale",
        "obs_signal_stale_over_45m",
        "runtime_snapshot_stale",
        "stale_metar",
    }
    if stale_tokens & token_set or (age is not None and age > 90):
        return "stale_observation", "restore freshness or keep city suppressed"
    if int(source_truth_row.get("scored_rows") or 0) <= 0:
        return "no_source_truth_sample", "collect live verification sample before trust upgrade"
    return "low_reliability_or_bootstrap", "keep conditional until source truth sample grows"
