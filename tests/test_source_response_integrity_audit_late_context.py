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

def test_classify_row_marks_forecast_above_daymax_after_peak_as_edge_candidate() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|forecast_above_daymax_after_peak|forecast_stale|model_cycle_stale",
        "scanned_strikes": "18|19|20",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues


def test_classify_row_keeps_closed_market_scan_out_of_source_hard_block() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak",
        "scanned_strikes": "28|29|30",
        "actual_bucket": "30",
        "actual_bucket_scanned": True,
        "topology_status": "tokenized_but_closed_or_paused",
        "open_child_market_count": 0,
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_forecast_above_daymax_with_taf_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|forecast_above_daymax_after_peak|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "30|31|32",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert classify_forecast_above_daymax(row, flags) == "hard"
    assert "source_conflict" in issues
    assert "forecast_above_daymax_post_peak_edge" not in issues


def test_classify_row_downgrades_post_peak_taf_forecast_conflict_with_clean_fact() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 5.0,
        "fastest_obs_source": "metar",
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|taf_conflict",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26|27|28",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_downgrades_closeout_taf_conflict_after_rollover_with_clean_fact() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "metar",
        "source_grade": "B",
        "primary_observed_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "27|28|29|30|31|32|33|34|35|36|37|38|39|40",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 14,
        "preview_verdict": "block_preview",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_actual_bucket_pending_intraday_allows_rollover_daymax() -> None:
    row = {
        "actual_bucket": "",
        "scanned_strikes": "27|28|29|30",
        "open_child_market_count": 4,
        "fastest_obs_age_min": 6.0,
        "day_max_c": 28.0,
        "day_max_time_local": "00:09",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "insufficient_trace",
    }

    assert actual_bucket_pending_intraday(row) is True


def test_classify_row_downgrades_rollover_nowcast_pending_bucket_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "wu",
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict",
        "scanned_strikes": "25|26|27|28|29|30|31|32|33|34|35",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "day_max_c": 30.0,
        "day_max_time_local": "00:09",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert actual_bucket_pending_intraday(row) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "actual_bucket_pending_intraday" in issues
    assert "actual_bucket_missing" not in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_wu_primary_late_mixed_support_conflict() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "metar",
        "source_grade": "C",
        "primary_observed_source": "wu",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26",
        "actual_bucket": "20",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "temperature_phase": "morning_build",
        "day_state": "UNSTABLE",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_downgrades_obs_supported_grade_d_post_peak_edge() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|stale_metar",
        "scanned_strikes": "28|29|30",
        "actual_bucket": "29",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_obs_supported_grade_d_with_live_nowcast_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_sparse_support|nowcast_conflict|metar_duplicate|nearby_partly_stale|pws_metar_divergence|stale_metar",
        "scanned_strikes": "18|19|20",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert support_only_nowcast_conflict(row, set(row["source_flags"].split("|"))) is False
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_soft_wu_metar_divergence_with_stale_metar_support() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 58.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence|wu_metar_soft_divergence",
        "scanned_strikes": "89|90|91|92|93",
        "actual_bucket": "91",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert soft_wu_metar_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_stale_metar_wu_support_divergence_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 32.0,
        "wu_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|wu_metar_divergence",
        "wu_metar_delta_c": 2.0,
        "source_consistency_score": 0.7,
        "nearby_support_rate": 0.8,
        "scanned_strikes": "28|29|30|31|32|33|34|35|36|37|38",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "ACCELERATING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert stale_metar_wu_support_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_clean_metar_primary_wu_support_divergence() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "metar",
        "metar_age_min": 7.0,
        "wu_age_min": 10.0,
        "source_grade": "B",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
        "scanned_strikes": "31|32|33|34|35|36|37|38|39|40|41|42|45",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "source_consistency_score": 1.0,
        "observation_trust_score": 0.83,
        "nearby_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "wu_metar_delta_c": -1.0,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues
