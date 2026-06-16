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
    metar_primary_wu_taf_missing_support_advisory,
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

def test_classify_row_downgrades_fresh_intraday_missing_bucket_to_warning() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support",
        "scanned_strikes": "65|66|67|68",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": None,
        "day_state": "",
        "temperature_phase": "",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert actual_bucket_pending_intraday(row) is True
    assert status == "warning"
    assert "actual_bucket_pending_intraday" in issues
    assert "actual_bucket_missing" not in issues


def test_classify_row_treats_intraday_pending_grade_d_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 74.0,
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_missing",
        "scanned_strikes": "75|78|79|80|81|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98|99|100|101|102",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": 17.0,
        "day_max_time_local": "00:13",
        "day_state": "PRE_SUNRISE",
        "temperature_phase": "morning_build",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    conflict_class = normalized_conflict_class(issues)
    gate_grade = effective_brain_grade(raw_source_grade=row["source_grade"], issues=issues)
    gate, cap, reason = brain_gate_recommendation(
        effective_grade=gate_grade,
        conflict_class=conflict_class,
        issues=issues,
    )

    assert actual_bucket_pending_intraday(row) is True
    assert status == "warning"
    assert "weak_source_grade_D_intraday_pending" in issues
    assert "weak_source_grade_D" not in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "actual_bucket_pending_intraday" in issues
    assert conflict_class == "grade_only_watch"
    assert gate_grade == "C"
    assert gate == "advisory_watch"
    assert cap == 62
    assert reason == "grade_only_watch"


def test_classify_row_keeps_stale_missing_bucket_critical() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 45.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support",
        "scanned_strikes": "65|66|67|68",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": None,
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
    }

    status, issues = classify_row(row)

    assert actual_bucket_pending_intraday(row) is False
    assert status == "critical"
    assert "actual_bucket_missing" in issues


def test_classify_row_downgrades_post_peak_conflict_to_late_context_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 4.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "closeout_mode|nowcast_conflict|wu_metar_divergence|forecast_above_daymax_after_peak",
        "scanned_strikes": "17|18|19|20",
        "actual_bucket": "18",
        "actual_bucket_scanned": True,
        "day_max_c": 18.2,
        "day_state": "STALLING",
        "temperature_phase": "past_peak",
        "thermal_movement": "post_peak_or_stalling",
        "thermal_opportunity": "settled_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_covered_grade_d_as_live_block_warning() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 20.0,
            "source_grade": "D",
            "source_flags": "nowcast_conflict",
            "scanned_strikes": "28|29|30",
            "actual_bucket": "29",
            "actual_bucket_scanned": True,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 3,
            "preview_verdict": "block_preview",
        }
    )

    assert status == "warning"
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues
    assert "source_conflict_or_closeout_flag" not in issues
    assert "weak_source_grade_D" not in issues


def test_classify_row_treats_grade_d_with_fresh_wu_actual_as_source_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|stale_metar",
        "scanned_strikes": "49|50|51|52|53|54|55|56|57|58|59|60|61|62|63",
        "actual_bucket": "61",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert grade_d_obs_support_advisory(row, set(row["source_flags"].split("|"))) is True
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "weak_source_grade_D" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_late_context_supported_pws_metar_split_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_mixed|consensus_mixed_support|nearby_all_stale|pws_duplicate|pws_metar_divergence",
        "scanned_strikes": "11|12|13|14|15",
        "actual_bucket": "13",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "thermal_movement": "post_peak_or_stalling",
        "temperature_phase": "morning_build",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": 0.0,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_pws_metar_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_supported_pws_nowcast_split_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "fastest_obs_source": "wu",
        "source_grade": "C",
        "source_flags": "consensus_mixed|consensus_mixed_support|consensus_wide_consensus_spread|nearby_all_stale|nowcast_conflict|pws_duplicate|pws_metar_divergence",
        "scanned_strikes": "11|12|13|14|15",
        "actual_bucket": "14",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "thermal_movement": "normal",
        "temperature_phase": "morning_build",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 3.0,
        "wu_metar_delta_c": 0.0,
        "observation_trust_score": 0.64,
        "source_consistency_score": 0.52,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert classify_grade_pressure(row, flags) == "advisory"
    assert classify_source_conflict(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_unsupported_pws_metar_split_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 0.0,
        "fastest_obs_source": "pws",
        "source_grade": "D",
        "source_flags": "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence",
        "scanned_strikes": "24|25|26|27|28",
        "actual_bucket": "27",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "thermal_movement": "post_peak_or_stalling",
        "pws_support_rate": 0.0,
        "pws_metar_divergence_rate": 1.0,
        "pws_metar_delta_c": -5.0,
        "wu_metar_delta_c": None,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_pws_metar_support_advisory(row, flags) is False
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_clean_observed_wu_metar_divergence_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 8.0,
        "fastest_obs_age_min": 3.0,
        "fastest_obs_source": "metar",
        "source_grade": "A",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
        "scanned_strikes": "31|32|33|34|35|36",
        "actual_bucket": "34",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "metar_age_min": 3.0,
        "wu_age_min": 7.0,
        "wu_metar_delta_c": 0.0,
        "source_consistency_score": 1.0,
        "observation_trust_score": 0.95,
        "nearby_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "source_conflict" not in issues
    assert "nowcast_conflict_advisory" in issues


def test_classify_row_keeps_taf_nowcast_wu_metar_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 8.0,
        "fastest_obs_age_min": 10.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "12|13|14|15|16",
        "actual_bucket": "14",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "wu_metar_delta_c": 2.0,
        "source_consistency_score": 0.52,
        "observation_trust_score": 0.34,
        "nearby_support_rate": 1.0,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is False
    assert classify_source_conflict(row, flags) == "hard"
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_support_only_nowcast_grade_d_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|nowcast_conflict|stale_metar",
        "scanned_strikes": "79|80|81|82|83",
        "actual_bucket": "82",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert support_only_nowcast_conflict(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_metar_primary_fresh_wu_taf_missing_nowcast_grade_d_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "primary_observed_source": "metar",
        "metar_age_min": 46.0,
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|nowcast_conflict|stale_metar|taf_missing",
        "scanned_strikes": "65|66|67|68|69|70|71|72|73|74|75",
        "actual_bucket": "73",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "wu_metar_delta_c": -0.7,
        "nearby_support_rate": 1.0,
        "source_consistency_score": 0.92,
        "observation_trust_score": 0.42,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert metar_primary_wu_taf_missing_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_fresh_last_good_metar_overrides_stale_qc_age() -> None:
    effective_age, qc_age, source = effective_metar_age_from_state(
        {"metar_age_min": 1438.0},
        {"last_good_metar": {"obs_age_min": 14.0, "raw": "LLBG 261220Z 32013KT 9999 FEW030 25/15 Q1014 NOSIG"}},
        now=datetime(2026, 5, 26, 12, 34, tzinfo=timezone.utc),
    )

    assert effective_age == 14.0
    assert qc_age == 1438.0
    assert source == "last_good_metar"


def test_classify_row_marks_qc_metar_age_mismatch_as_warning_not_critical() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 26.0,
            "fastest_obs_age_min": 14.0,
            "source_grade": "D",
            "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar",
            "metar_age_source": "last_good_metar",
            "scanned_strikes": "19|20|21|22|23|24|25|26|27|28|29|30",
            "actual_bucket": "26",
            "actual_bucket_scanned": True,
            "topology_status": "child_market_open",
            "open_child_market_count": 5,
            "preview_verdict": "block_preview",
        }
    )

    assert status == "warning"
    assert "qc_metar_age_stale_vs_last_good_metar" in issues
    assert "weak_source_grade_D_live_block" in issues
    assert "obs_signal_stale_over_45m" not in issues
    assert "weak_source_grade_D" not in issues


def test_classify_row_downgrades_city_qc_stale_when_obs_and_market_are_fresh() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 55.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "",
        "scanned_strikes": "78|79|80",
        "actual_bucket": "79",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert observation_and_market_fresh(row) is True
    assert "city_qc_stale_advisory_obs_fresh" in issues
    assert "city_qc_stale_over_45m" not in issues


def test_classify_row_keeps_city_qc_stale_warning_when_obs_are_stale() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 55.0,
        "fastest_obs_age_min": 30.0,
        "source_grade": "B",
        "source_flags": "",
        "scanned_strikes": "78|79|80",
        "actual_bucket": "79",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)

    assert observation_and_market_fresh(row) is False
    assert "city_qc_stale_over_45m" in issues
    assert "city_qc_stale_advisory_obs_fresh" not in issues


def test_classify_row_keeps_uncovered_grade_d_critical() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 20.0,
            "source_grade": "D",
            "scanned_strikes": "28|30",
            "actual_bucket": "29",
            "actual_bucket_scanned": False,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 2,
        }
    )

    assert status == "critical"
    assert "weak_source_grade_D" in issues
    assert "actual_bucket_not_scanned" in issues


def test_classify_row_separates_closeout_mode_from_source_conflict() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 12.0,
            "source_grade": "B",
            "source_flags": "closeout_mode|consensus_sparse_support",
            "scanned_strikes": "7|8|9",
            "actual_bucket": "8",
            "actual_bucket_scanned": True,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 3,
        }
    )

    assert status == "warning"
    assert "closeout_mode_active" in issues
    assert "source_conflict" not in issues
    assert "source_conflict_or_closeout_flag" not in issues


def test_classify_row_marks_fresh_nowcast_only_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|forecast_stale|model_cycle_stale|nowcast_conflict",
        "scanned_strikes": "52|53|54",
        "actual_bucket": "53",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_local_hotspot_divergence_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 2.0,
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|nowcast_conflict|pws_metar_divergence",
        "scanned_strikes": "30|31|32|33|34",
        "actual_bucket": "32",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_local_hotspot_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_closeout_support_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "29|30|31|32|33|34|35|36|37",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_wu_primary_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_closeout_support_conflict_as_advisory_for_grade_c() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "C",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "29|30|31|32|33|34|35|36|37",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_wu_primary_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "medium_source_grade_C_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues
