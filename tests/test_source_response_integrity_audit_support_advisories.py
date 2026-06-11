from __future__ import annotations

import json
from datetime import datetime, timezone

from scripts.source_response_integrity_audit import (
    actual_bucket_pending_intraday,
    build_payload,
    classify_forecast_above_daymax,
    classify_grade_pressure,
    classify_row,
    classify_source_conflict,
    clean_observed_support_divergence_advisory,
    effective_metar_age_from_state,
    grade_d_obs_support_advisory,
    late_context_clean_metar_wu_taf_nowcast_advisory,
    late_context_local_hotspot_advisory,
    late_context_pws_metar_support_advisory,
    late_context_metar_wu_support_advisory,
    metar_wu_support_divergence_advisory,
    late_context_wu_primary_support_advisory,
    observation_and_market_fresh,
    soft_wu_metar_divergence_advisory,
    stale_metar_wu_support_divergence_advisory,
    supported_pws_nowcast_conflict_advisory,
    support_only_nowcast_conflict,
    wu_primary_taf_support_advisory,
    wu_primary_taf_missing_support_advisory,
)
from scripts.source_brain_policy import (
    brain_gate_recommendation,
    effective_brain_grade,
    normalized_conflict_class,
)

def test_classify_row_treats_metar_wu_support_divergence_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "metar_age_min": 25.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|stale_metar|wu_metar_divergence",
        "scanned_strikes": "55|60|61|62|63|64|65|66|67|68|69|70|71|72|73|74|79|80|81|82|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98",
        "actual_bucket": "75",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert metar_wu_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_wu_divergence_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 4.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "metar",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nearby_all_stale|wu_metar_divergence",
        "scanned_strikes": "13|14|15|16|17|18|19|20|21|22|23|24",
        "actual_bucket": "24",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert metar_wu_support_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_support_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26",
        "actual_bucket": "18",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "UNSTABLE",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_late_taf_only_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 58.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|stale_metar|taf_conflict",
        "scanned_strikes": "21|22|23|24|25|26|27|28|29|30|31|32|33",
        "actual_bucket": "30",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 13,
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_missing_support_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "metar_age_min": 56.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing",
        "scanned_strikes": "75|76|77|78|79|80|81|82|83|84|85|86|87|88|89|90|91|92|93|94",
        "actual_bucket": "82",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 20,
        "temperature_phase": "morning_build",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_missing_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_missing_soft_wu_metar_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 163.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing|wu_metar_soft_divergence",
        "scanned_strikes": "75|76|77|78|79|80|81|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98|99|100|101|102",
        "actual_bucket": "63",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_missing_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_supported_pws_nowcast_with_small_wu_delta_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 4.0,
        "wu_age_min": 9.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "metar",
        "source_flags": "consensus_mixed|consensus_mixed_support|metar_duplicate|nowcast_conflict|pws_metar_divergence",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": -1.0,
        "observation_trust_score": 0.68,
        "source_consistency_score": 0.52,
        "scanned_strikes": "11|12|13|14|15|16|17|18|19|20|21|23",
        "actual_bucket": "15",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 12,
        "temperature_phase": "morning_build",
        "day_state": "BUILDING",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_eglc_like_low_trust_clean_wu_pws_nowcast_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.52,
        "fastest_obs_age_min": 8.0,
        "metar_age_min": 8.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_mixed|consensus_mixed_support|metar_duplicate|nowcast_conflict|pws_metar_divergence",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": 0.0,
        "observation_trust_score": 0.44,
        "source_consistency_score": 0.52,
        "scanned_strikes": "11|12|13|14|15|16|17|18|19|20|21|23",
        "actual_bucket": "15",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "STALLING",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_zbaa_like_clean_late_taf_nowcast_context_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nearby_all_stale|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "wu_metar_delta_c": 0.0,
        "source_consistency_score": 0.56,
        "observation_trust_score": 0.59,
        "scanned_strikes": "22|23|24|25|26|27|28|29|30|31|32|33",
        "actual_bucket": "28",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 12,
        "temperature_phase": "past_peak",
        "day_state": "UNSTABLE",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_clean_metar_wu_taf_nowcast_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert classify_grade_pressure(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "medium_source_grade_C" not in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_wu_primary_taf_missing_with_pws_divergence_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 5.0,
        "source_grade": "C",
        "primary_observed_source": "wu",
        "fastest_obs_source": "pws",
        "source_flags": "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|nowcast_conflict|pws_metar_divergence|taf_missing",
        "scanned_strikes": "22|23|24|25|26|27|28",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 7,
        "temperature_phase": "morning_build",
        "day_state": "BUILDING",
        "thermal_movement": "slow_warm",
        "preview_verdict": "block_preview",
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert wu_primary_taf_missing_support_advisory(row, flags) is False
    assert classify_source_conflict(row, flags) == "hard"
    assert "source_conflict" in issues
    assert "medium_source_grade_C" in issues
    assert "medium_source_grade_C_advisory" not in issues


def test_classify_row_treats_wu_primary_closeout_taf_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "27|28|29|30|31|32|33|34|35|36|37|38|39|40",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_primary_wu_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "metar_age_min": 47.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|wu_metar_divergence",
        "scanned_strikes": "12|13|14|15|16|17|18|19|20|21|22",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_metar_wu_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_primary_taf_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 41.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "25|26|27|28|29|30|31|32|33|34|35|36|37|40",
        "actual_bucket": "34",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_metar_wu_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_taf_plus_nowcast_with_clean_fact_as_advisory() -> None:
    base = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "nowcast_conflict|taf_conflict",
        "scanned_strikes": "31|32|33",
        "actual_bucket": "32",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(dict(base))
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues

    grade_c = dict(base, source_grade="C", source_flags="nowcast_conflict|forecast_above_daymax_after_peak")
    _status, issues = classify_row(grade_c)
    assert "source_conflict" in issues
    assert "medium_source_grade_C" in issues


def test_classify_row_treats_pure_taf_mapping_with_clean_fact_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|taf_conflict",
        "scanned_strikes": "16|17|18",
        "actual_bucket": "17",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "taf_advisory"
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_grade_c_taf_mapping_with_clean_fact_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "source_grade": "C",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
        "scanned_strikes": "27|28|29|30",
        "actual_bucket": "29",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "taf_advisory"
    assert "taf_conflict_advisory" in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues
    assert "source_conflict" not in issues


def test_classify_row_marks_grade_c_model_stale_pressure_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_stale|model_cycle_stale|nowcast_conflict",
        "scanned_strikes": "15|16|17",
        "actual_bucket": "16",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_grade_pressure(row, set(row["source_flags"].split("|"))) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_keeps_grade_c_source_divergence_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|pws_metar_divergence|forecast_stale",
        "scanned_strikes": "24|25|26",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)

    assert classify_grade_pressure(row, set(row["source_flags"].split("|"))) == "hard"
    assert "medium_source_grade_C" in issues
    assert "medium_source_grade_C_advisory" not in issues
