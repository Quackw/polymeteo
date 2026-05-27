from __future__ import annotations

from scripts.polymeteo_2_0_strategy_branch_report import (
    SimTrade,
    build_avoid_summary,
    build_herbie_correction_branches,
    build_herbie_correction_summary,
    summarize_trades,
)


def test_build_avoid_summary_counts_saved_and_missed_yes() -> None:
    summary = build_avoid_summary(
        [
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-09",
                "market_label": "24",
                "edge_pct": -12.0,
                "edge_status": "avoid_or_expensive",
                "warning_flags": "far_above_observed_max",
                "truth_finality": "confirmed",
                "yes_resolved": False,
            },
            {
                "icao": "EGLC",
                "city": "London",
                "local_date": "2026-05-09",
                "market_label": "18",
                "edge_pct": -6.0,
                "edge_status": "study_only",
                "warning_flags": "",
                "truth_finality": "confirmed",
                "yes_resolved": True,
            },
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-05-09",
                "market_label": "27",
                "edge_pct": 2.0,
                "edge_status": "study_only",
                "warning_flags": "",
                "truth_finality": "confirmed",
                "yes_resolved": True,
            },
        ]
    )

    assert summary["candidates"] == 2
    assert summary["settled"] == 2
    assert summary["saved_bad_yes"] == 1
    assert summary["missed_yes_winners"] == 1
    assert summary["confirmed_save_rate"] == 0.5


def test_herbie_correction_branches_compare_raw_corrected_yes_and_no() -> None:
    branches = build_herbie_correction_branches(
        [
            {
                "icao": "LTFM",
                "local_date": "2026-05-09",
                "raw_bucket_c": 23,
                "corrected_bucket_c": 24,
            }
        ],
        [
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-09",
                "bucket_c": 23,
                "market_label": "23",
                "market_probability": 0.7,
                "truth_finality": "confirmed",
                "yes_resolved": False,
            },
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-09",
                "bucket_c": 24,
                "market_label": "24",
                "market_probability": 0.3,
                "truth_finality": "confirmed",
                "yes_resolved": True,
            },
        ],
    )

    assert branches["I_herbie_raw_bucket_yes"][0].won is False
    assert branches["J_herbie_corrected_bucket_yes"][0].won is True
    assert branches["K_herbie_corrected_switch_yes"][0].won is True
    assert branches["L_corrected_avoid_raw_bucket_no"][0].won is True


def test_herbie_correction_summary_scores_raw_vs_corrected() -> None:
    summary = build_herbie_correction_summary(
        [
            {
                "window_type": "T_minus_6h",
                "icao": "LTFM",
                "correction_applied": True,
                "raw_bucket_c": 23,
                "corrected_bucket_c": 24,
                "raw_bucket_error": -1,
                "corrected_bucket_error": 0,
                "outcome": "improved",
            },
            {
                "window_type": "T_minus_6h",
                "icao": "LTFM",
                "correction_applied": True,
                "raw_bucket_c": 24,
                "corrected_bucket_c": 25,
                "raw_bucket_error": 0,
                "corrected_bucket_error": 1,
                "outcome": "worse",
            },
        ]
    )

    assert summary["rows"] == 2
    assert summary["changed_bucket_rows"] == 2
    assert summary["raw_exact"] == 0.5
    assert summary["corrected_exact"] == 0.5
    assert summary["by_window"]["T_minus_6h"]["improved"] == 1
    assert summary["by_city"]["LTFM"]["worse"] == 1


def test_summarize_trades_reports_unique_contracts() -> None:
    summary = summarize_trades(
        "demo",
        [
            SimTrade("demo", "Istanbul", "LTFM", "2026-05-09", "YES", "24", 0.5, True, 100.0, "confirmed", ""),
            SimTrade("demo", "Istanbul", "LTFM", "2026-05-09", "YES", "24", 0.5, True, 100.0, "confirmed", ""),
            SimTrade("demo", "Istanbul", "LTFM", "2026-05-09", "YES", "25", 0.5, False, -100.0, "provisional", ""),
        ],
    )

    assert summary["signals"] == 3
    assert summary["unique_contracts"] == 2
    assert summary["confirmed_unique_contracts"] == 1
