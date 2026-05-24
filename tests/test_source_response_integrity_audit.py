from __future__ import annotations

from scripts.source_response_integrity_audit import classify_row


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
