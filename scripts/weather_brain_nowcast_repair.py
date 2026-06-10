"""Nowcast repair classifier for weather-brain source drilldown.

Pure helper extracted from the runner-facing source reliability board. It
classifies nowcast-vs-observed support gaps for diagnostics only; it does not
change source policy, Telegram readiness, paper permissions, or live gates.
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


def nowcast_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    issues = {str(item).lower() for item in detail.get("issues") or []}
    current_flags = {str(item).lower() for item in detail.get("current_response_source_flags") or []} or flags
    current_issues = {str(item).lower() for item in detail.get("current_response_issues") or []} or issues
    thermal = {str(item).lower() for item in detail.get("thermal_issues") or []}
    preview_reason = str(detail.get("preview_blocking_reason") or "").lower()
    preview_gates = str(detail.get("preview_blocking_gates") or "").lower()
    metar_age = _safe_float(detail.get("metar_age_min"))
    fastest_age = _safe_float(detail.get("freshest_age_min"))
    wu_delta = _safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = _safe_float(detail.get("pws_metar_delta_c"))
    consistency = _safe_float(detail.get("source_consistency_score"))
    pws_support = _safe_float(detail.get("pws_support_rate"))
    pws_divergence = _safe_float(detail.get("pws_metar_divergence_rate"))
    nearby_support = _safe_float(detail.get("nearby_support_rate"))
    fastest_source = str(detail.get("fastest_source") or "").lower()
    stale_or_weak_support = (
        "nearby_all_stale" in current_flags
        or "stale_metar" in current_flags
        or "weak_source_grade_d_obs_support_advisory" in current_issues
    )
    fresh_backup_support_over_stale_primary = (
        fastest_source in {"wu", "pws"}
        and fastest_age is not None
        and fastest_age <= 10
        and metar_age is not None
        and metar_age > 20
        and wu_delta is not None
        and abs(wu_delta) <= 1.0
        and (pws_delta is None or abs(pws_delta) <= 1.5)
        and consistency is not None
        and consistency >= 0.85
        and (pws_divergence is None or pws_divergence <= 0.25)
        and (nearby_support is None or nearby_support >= 0.75)
    )
    coherent_observed_support = (
        (not stale_or_weak_support or fresh_backup_support_over_stale_primary)
        and fastest_age is not None
        and fastest_age <= 10
        and wu_delta is not None
        and (abs(wu_delta) <= 0.5 or fresh_backup_support_over_stale_primary)
        and (pws_delta is None or abs(pws_delta) <= 1.5)
        and consistency is not None
        and consistency >= 0.85
        and (pws_support is None or pws_support >= 0.75)
        and (pws_divergence is None or pws_divergence <= 0.25)
        and (nearby_support is None or nearby_support >= 0.75)
    )
    tags: list[str] = []
    if "forecast_conflict" in thermal:
        tags.append("forecast_conflict")
    if "base_config_error" in preview_gates or "base/config/data contract" in preview_reason:
        tags.append("base_config_error")
    if "nightly policy rows are missing" in preview_reason:
        tags.append("missing_nightly_policy_rows")
    if "shadow-only mode" in preview_reason:
        tags.append("shadow_only_policy")
    if fresh_backup_support_over_stale_primary:
        tags.append("fresh_backup_support_over_stale_primary")
    if coherent_observed_support:
        tags.append("coherent_observed_support")
    if not coherent_observed_support and (stale_or_weak_support or (metar_age is not None and metar_age > 30)):
        tags.append("stale_observed_support")
    if "weak_source_grade_d_obs_support_advisory" in current_issues:
        tags.append("weak_observed_support")
    if not coherent_observed_support and fastest_source == "wu" and (metar_age is not None and metar_age > 20):
        tags.append("wu_leads_stale_metar")
    if not tags:
        tags.append("nowcast_observed_disagreement")

    if "base_config_error" in tags:
        repair_class = "repair_base_config_before_nowcast_promotion"
        next_step = "repair city base/config/data contract before judging nowcast against observed trace"
    elif "missing_nightly_policy_rows" in tags:
        repair_class = "repair_policy_rows_before_nowcast_promotion"
        next_step = "restore nightly policy rows, then compare nowcast against fresh observed heating path"
    elif "shadow_only_policy" in tags:
        repair_class = "shadow_policy_nowcast_review"
        next_step = "keep shadow-only until nowcast/observed disagreement is replayed through current policy"
    elif "coherent_observed_support" in tags:
        repair_class = "direct_nowcast_vs_observed_replay"
        if "fresh_backup_support_over_stale_primary" in tags:
            next_step = "compare nowcast against fresh WU/PWS observed trace while keeping stale primary deweighted for this local window"
        else:
            next_step = "compare nowcast against coherent WU/METAR/PWS observed trace for this local window"
    elif "stale_observed_support" in tags or "weak_observed_support" in tags or "wu_leads_stale_metar" in tags:
        repair_class = "repair_observed_support_before_nowcast_judgment"
        next_step = "refresh observed support and re-score nowcast against temperature trace"
    else:
        repair_class = "direct_nowcast_vs_observed_replay"
        next_step = "compare nowcast, METAR/WU, and observed temperature trace for this local window"

    return {
        "nowcast_repair_class": repair_class,
        "nowcast_repair_tags": tags,
        "next_nowcast_repair_step": next_step,
    }
