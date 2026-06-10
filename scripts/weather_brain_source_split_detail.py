"""Observed-source split classifier for weather-brain source drilldown.

This module is intentionally pure and side-effect free. It is split out of the
large source reliability drilldown board so the classifier can be tested and
maintained without touching the runner-facing board entrypoint.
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


def _market_bucket_to_c(value: Any, unit: Any) -> float | None:
    bucket = _safe_float(value)
    if bucket is None:
        return None
    unit_text = str(unit or "").strip().upper()
    if unit_text == "F":
        return (bucket - 32.0) * 5.0 / 9.0
    return bucket


def observed_source_split_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    metar_temp = _safe_float(detail.get("metar_observed_temp_c"))
    wu_temp = _safe_float(detail.get("wu_observed_temp_c"))
    pws_temp = _safe_float(detail.get("pws_observed_temp_c"))
    day_max = _safe_float(detail.get("day_max_c"))
    actual_bucket_market = _safe_float(detail.get("actual_bucket"))
    actual_bucket_unit = str(detail.get("actual_bucket_unit") or detail.get("unit") or "").strip().upper()
    actual_bucket_c = _market_bucket_to_c(actual_bucket_market, actual_bucket_unit)
    consistency = _safe_float(detail.get("source_consistency_score"))
    trust = _safe_float(detail.get("observation_trust_score"))
    wu_delta = _safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = _safe_float(detail.get("pws_metar_delta_c"))

    tags: list[str] = []
    backup_temps = [value for value in (wu_temp, pws_temp) if value is not None]
    if consistency is not None and consistency < 0.5:
        tags.append("low_source_consistency")
    if trust is not None and trust < 0.5:
        tags.append("low_observation_trust")
    if wu_delta is not None and abs(wu_delta) >= 2.0:
        tags.append("wu_metar_split")
    if pws_delta is not None and abs(pws_delta) >= 2.0:
        tags.append("pws_metar_split")
    if metar_temp is not None and backup_temps:
        warmer_backups = [value for value in backup_temps if value - metar_temp >= 1.5]
        colder_backups = [value for value in backup_temps if metar_temp - value >= 1.5]
        if warmer_backups and len(warmer_backups) == len(backup_temps):
            tags.append("primary_metar_cold_vs_backups")
        elif colder_backups and len(colder_backups) == len(backup_temps):
            tags.append("primary_metar_warm_vs_backups")
        elif warmer_backups or colder_backups:
            tags.append("primary_metar_split_vs_one_backup")
    if wu_temp is not None and pws_temp is not None and abs(wu_temp - pws_temp) >= 2.0:
        tags.append("backup_sources_disagree")
    if day_max is not None:
        if pws_temp is not None and abs(pws_temp - day_max) <= 0.5:
            tags.append("pws_matches_daymax")
        if wu_temp is not None and abs(wu_temp - day_max) <= 0.5:
            tags.append("wu_matches_daymax")
        if metar_temp is not None and abs(metar_temp - day_max) <= 0.5:
            tags.append("metar_matches_daymax")
    if actual_bucket_unit == "F" and actual_bucket_c is not None:
        tags.append("actual_bucket_unit_normalized")
    if actual_bucket_c is not None:
        if pws_temp is not None and abs(pws_temp - actual_bucket_c) <= 0.5:
            tags.append("pws_matches_actual_bucket")
        if wu_temp is not None and abs(wu_temp - actual_bucket_c) <= 0.5:
            tags.append("wu_matches_actual_bucket")
        if metar_temp is not None and abs(metar_temp - actual_bucket_c) <= 0.5:
            tags.append("metar_matches_actual_bucket")

    source_temps = {
        name: value
        for name, value in {
            "metar": metar_temp,
            "wu": wu_temp,
            "pws": pws_temp,
        }.items()
        if value is not None
    }
    source_errors = (
        {name: round(abs(value - actual_bucket_c), 2) for name, value in source_temps.items()}
        if actual_bucket_c is not None
        else {}
    )
    source_signed_errors = (
        {name: round(value - actual_bucket_c, 2) for name, value in source_temps.items()}
        if actual_bucket_c is not None
        else {}
    )
    exact_sources = sorted(name for name, error in source_errors.items() if error <= 0.5)
    min_error = min(source_errors.values()) if source_errors else None
    closest_sources = sorted(name for name, error in source_errors.items() if min_error is not None and error == min_error)
    current_split_sample_count = 1 if actual_bucket_c is not None and source_temps else 0
    preferred_source: str | None = None
    deweight_candidates: list[str] = []
    if actual_bucket_c is None or not source_errors:
        split_decision = "missing_actual_bucket_or_observed_source"
        source_split_operator_decision = "collect actual bucket and observed-source values before choosing/deweighting any source"
    elif len(exact_sources) == 1:
        preferred_source = exact_sources[0]
        deweight_candidates = sorted(name for name, error in source_errors.items() if name != preferred_source and error >= 1.5)
        split_decision = "single_observed_source_matches_truth"
        source_split_operator_decision = (
            f"prefer {preferred_source} for this replay sample"
            + (f"; deweight {','.join(deweight_candidates)} candidates until more samples clear" if deweight_candidates else "")
        )
    elif len(exact_sources) > 1:
        split_decision = "multiple_observed_sources_match_truth"
        source_split_operator_decision = "observed sources agree with truth closely enough; replay nowcast before source deweight"
    elif len(closest_sources) > 1:
        closest_values = [source_temps[name] for name in closest_sources if name in source_temps]
        truth_between_sources = (
            actual_bucket_c is not None
            and closest_values
            and min(closest_values) < actual_bucket_c < max(closest_values)
        )
        all_closest_same_value = len({round(value, 2) for value in closest_values}) == 1
        if truth_between_sources:
            split_decision = "truth_between_split_sources"
            source_split_operator_decision = "do not choose a source from this sample; keep hard/review-only until replay sample separates METAR/WU/PWS"
        elif all_closest_same_value:
            split_decision = "observed_sources_coherent_but_miss_truth"
            source_split_operator_decision = "observed sources agree with each other but miss truth; replay nowcast/daymax path before source deweight"
        else:
            split_decision = "multiple_closest_sources_unresolved"
            source_split_operator_decision = "multiple observed sources are equally close; collect more replay samples before source deweight"
    else:
        preferred_source = closest_sources[0] if closest_sources else None
        deweight_candidates = sorted(
            name for name, error in source_errors.items() if preferred_source and name != preferred_source and error >= 2.0
        )
        split_decision = "closest_observed_source_candidate"
        source_split_operator_decision = (
            f"{preferred_source} is closest to truth in this sample, but require replay durability before strict/TG review"
            if preferred_source
            else "collect more source truth before source decision"
        )

    if (
        split_decision in {"truth_between_split_sources", "closest_observed_source_candidate"}
        and ("low_observation_trust" in tags or "low_source_consistency" in tags)
    ):
        split_decision = f"{split_decision}_low_trust"
        source_split_operator_decision += "; low trust/consistency keeps this as source repair evidence"

    if "primary_metar_cold_vs_backups" in tags and {"pws_matches_daymax", "pws_matches_actual_bucket"} & set(tags):
        split_class = "primary_metar_cold_backup_supports_daymax"
        repair_step = "replay in-window trace; if WU/PWS continue to match observed bucket, deweight METAR for this regime before strict/TG review"
    elif "primary_metar_cold_vs_backups" in tags or "primary_metar_warm_vs_backups" in tags:
        split_class = "primary_metar_vs_backup_split"
        repair_step = "replay METAR/WU/PWS split against observed bucket and choose/deweight noisy source before strict/TG review"
    elif "backup_sources_disagree" in tags:
        split_class = "backup_sources_disagree"
        repair_step = "collect fresh in-window backup-source sample before judging nowcast or source promotion"
    elif {"wu_metar_split", "pws_metar_split"} & set(tags):
        split_class = "observed_sources_split"
        repair_step = "compare observed-source split against active bucket truth before source trust upgrade"
    elif backup_temps and metar_temp is not None:
        split_class = "observed_sources_coherent"
        repair_step = "observed sources are coherent enough; replay nowcast against observed heating path"
    else:
        split_class = "observed_split_insufficient"
        repair_step = "collect fresh METAR/WU/PWS observed trace before source promotion"

    if split_class == "observed_sources_coherent" and (
        "low_observation_trust" in tags
        or "low_source_consistency" in tags
    ):
        split_class = "observed_sources_coherent_low_trust"
        repair_step = "observed sources are directionally coherent, but trust/support is too weak; refresh observed trace before nowcast promotion"

    temps = {
        "metar": metar_temp,
        "wu": wu_temp,
        "pws": pws_temp,
        "day_max": day_max,
    }
    if actual_bucket_market is not None and actual_bucket_unit == "F":
        temps["actual_bucket_market_F"] = actual_bucket_market
        temps["actual_bucket_c"] = round(actual_bucket_c, 1) if actual_bucket_c is not None else None
    else:
        temps["actual_bucket"] = actual_bucket_c
    summary = ", ".join(f"{name}={value}" for name, value in temps.items() if value is not None)
    return {
        "actual_bucket_c": round(actual_bucket_c, 2) if actual_bucket_c is not None else None,
        "actual_bucket_unit": actual_bucket_unit or None,
        "observed_source_errors_c": source_errors,
        "observed_source_signed_errors_c": source_signed_errors,
        "observed_source_exact_match_sources": exact_sources,
        "observed_source_closest_sources": closest_sources,
        "observed_source_split_sample_count": current_split_sample_count,
        "observed_source_split_min_samples": 3,
        "observed_source_split_rows_to_resolution": max(0, 3 - current_split_sample_count),
        "observed_source_split_sample_state": "current_snapshot_only" if current_split_sample_count else "missing_current_snapshot",
        "observed_source_split_decision": split_decision,
        "observed_source_preferred_source": preferred_source,
        "observed_source_deweight_candidates": deweight_candidates,
        "observed_source_split_operator_decision": source_split_operator_decision,
        "observed_source_split_class": split_class,
        "observed_source_split_tags": sorted(dict.fromkeys(tags)),
        "observed_source_split_summary": summary or None,
        "suggested_source_repair_step": repair_step,
    }
