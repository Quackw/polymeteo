"""Hard source diagnostic classifier for weather-brain source repair.

Pure helper extracted from the runner-facing source reliability board. It only
classifies already-computed source details for operator diagnostics and does
not change source policy, Telegram readiness, paper permissions, or live gates.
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


def hard_source_diagnostic(
    *,
    hard_source: bool,
    root_cause_name: str,
    detail: Mapping[str, Any],
) -> dict[str, Any]:
    if not hard_source:
        return {
            "hard_source_diagnostic_class": None,
            "hard_source_diagnostic_components": [],
            "hard_source_operator_reason": None,
        }

    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    components: list[str] = []
    if "taf_conflict" in flags:
        components.append("taf_conflict")
    if "taf_missing" in flags:
        components.append("taf_missing")
    if "nowcast_conflict" in flags:
        components.append("nowcast_conflict")
    if "wu_metar_divergence" in flags:
        components.append("wu_metar_divergence")
    if "pws_metar_divergence" in flags:
        components.append("pws_metar_divergence")
    if "closeout_mode" in flags:
        components.append("closeout_context")
    if "forecast_above_daymax_after_peak" in flags:
        components.append("forecast_above_observed_daymax")
    if "nearby_all_stale" in flags:
        components.append("stale_nearby_support")

    wu_delta = _safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = _safe_float(detail.get("pws_metar_delta_c"))
    consistency = _safe_float(detail.get("source_consistency_score"))
    trust = _safe_float(detail.get("observation_trust_score"))
    if wu_delta is not None and abs(wu_delta) >= 2.0:
        components.append("high_wu_metar_delta")
    if pws_delta is not None and abs(pws_delta) >= 2.0:
        components.append("high_pws_metar_delta")
    if consistency is not None and consistency < 0.5:
        components.append("low_source_consistency")
    if trust is not None and trust < 0.5:
        components.append("low_observation_trust")

    if root_cause_name == "taf_observed_source_divergence":
        diagnostic_class = "multi_source_truth_conflict"
        reason = (
            "TAF, nowcast, and observed-source disagreement are active together; "
            "keep out of strict/TG until replay or deweighting proves the correct source."
        )
    elif root_cause_name == "observed_source_preference_conflict" and detail.get(
        "observed_source_durable_decision"
    ) in {
        "preferred_source_candidate_review_only",
        "closest_source_candidate_review_only",
    }:
        diagnostic_class = "observed_source_preference_review_ready"
        preferred = detail.get("observed_source_durable_preferred_source") or "preferred observed source"
        reason = (
            f"{preferred} has durable truth support, but this is operator-review evidence only; "
            "keep TG/live suppressed until full strict gate is clean."
        )
    elif root_cause_name == "observed_source_preference_conflict":
        diagnostic_class = "observed_source_preference_conflict"
        reason = (
            "Observed sources diverge around the active bucket; collect or replay source split samples "
            "before strict/TG readiness."
        )
    elif root_cause_name == "nowcast_conflict" and detail.get("observed_source_split_class") in {
        "primary_metar_cold_backup_supports_daymax",
        "primary_metar_vs_backup_split",
        "backup_sources_disagree",
        "observed_sources_split",
        "observed_sources_coherent_low_trust",
    }:
        diagnostic_class = "observed_source_split_conflict"
        reason = (
            "Observed sources disagree around the active bucket; choose or deweight the noisy source "
            "before judging nowcast or strict/TG readiness."
        )
    elif root_cause_name == "taf_conflict" and detail.get("observed_source_durable_decision") in {
        "preferred_source_candidate_review_only",
        "closest_source_candidate_review_only",
    }:
        diagnostic_class = "observed_source_preference_review_ready"
        preferred = detail.get("observed_source_durable_preferred_source") or "preferred observed source"
        reason = (
            f"{preferred} has durable truth support through the TAF-vs-observed conflict, but this is operator-review evidence only; "
            "keep TG/live suppressed until full strict gate is clean."
        )
    elif root_cause_name == "taf_conflict" and detail.get("observed_source_split_class") in {
        "primary_metar_cold_backup_supports_daymax",
        "primary_metar_vs_backup_split",
        "backup_sources_disagree",
        "observed_sources_split",
        "observed_sources_coherent_low_trust",
    }:
        diagnostic_class = "observed_source_split_conflict"
        reason = (
            "TAF conflict is riding on an unresolved observed-source split; choose or deweight the noisy source "
            "before judging TAF alignment or strict/TG readiness."
        )
    elif root_cause_name == "source_conflict":
        diagnostic_class = "generic_hard_source_conflict"
        reason = "Source conflict is still too broad for promotion; classify into a narrower repair before strict/TG use."
    else:
        diagnostic_class = root_cause_name or "hard_source_repair"
        reason = "Hard source repair is required before strict/TG promotion."

    return {
        "hard_source_diagnostic_class": diagnostic_class,
        "hard_source_diagnostic_components": sorted(dict.fromkeys(components)),
        "hard_source_operator_reason": reason,
    }
