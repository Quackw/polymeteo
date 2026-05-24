from __future__ import annotations

from scripts.source_response_integrity_audit import (
    classify_forecast_above_daymax,
    classify_grade_pressure,
    classify_row,
    classify_source_conflict,
    observation_and_market_fresh,
)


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


def test_classify_row_keeps_taf_or_grade_c_nowcast_conflict_hard() -> None:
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
    assert "source_conflict" in issues
    assert "nowcast_conflict_advisory" not in issues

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
        "source_flags": "closeout_mode|forecast_above_daymax_after_peak|taf_conflict",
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
