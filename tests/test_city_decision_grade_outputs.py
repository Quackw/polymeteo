from datetime import datetime, timezone
from pathlib import Path

from scripts.polymeteo_city_decision_grade_outputs import build_ci_rows, build_report, render_table


def sample_row(**overrides):
    base = {
        "city": "Seattle",
        "icao": "KSEA",
        "station_day_n": 5,
        "mae": 0.21,
        "mae_ci": "[0.10, 0.30]",
        "mae_ci_low": 0.10,
        "mae_ci_high": 0.30,
        "mae_ci_width": 0.20,
        "bias": -0.05,
        "bias_ci": "[-0.10, 0.00]",
        "bias_ci_low": -0.10,
        "bias_ci_high": 0.00,
        "bias_ci_width": 0.10,
        "contract_hit_rate": 0.8,
        "hit_rate_ci": "[60.00%, 90.00%]",
        "hit_rate_ci_low": 0.6,
        "hit_rate_ci_high": 0.9,
        "hit_rate_ci_width": 0.3,
        "overforecast_share": 0.2,
        "overforecast_ci": "[10.00%, 30.00%]",
        "overforecast_ci_low": 0.1,
        "overforecast_ci_high": 0.3,
        "overforecast_ci_width": 0.2,
        "statistical_reliability": "high",
        "statistical_reliability_reason": "enough data",
        "sample_note": "enough for provisional city-level profile",
        "trust_level": "high",
        "promotion_eligibility": "ready now",
        "stability_score": 81.0,
        "quality_rank": 1,
        "stability_rank": 1,
        "confidence_rank": 2,
        "sample_adequacy_rank": 1,
        "overall_robustness_rank": 1,
        "rolling_week_stability": 0.1,
        "closeout_consistency": 0.05,
        "drift_detection": "none",
        "regime_change_warning": "",
        "raw_vs_robust_conflict": False,
        "raw_vs_robust_conflict_reason": "",
        "daily_stability_status": "stable",
        "promotion_reason": "strong metrics",
    }
    base.update(overrides)
    return base


def test_render_table_handles_empty_rows():
    assert render_table(["A"], []) == "_нет данных_"


def test_build_ci_rows_expands_metrics():
    rows = build_ci_rows([sample_row()])
    assert len(rows) == 4
    metrics = {row["metric"] for row in rows}
    assert metrics == {"mae", "bias", "contract_hit_rate", "overforecast_share"}


def test_build_report_includes_artifacts_and_sections():
    report = build_report(
        [sample_row()],
        report_path=Path("reports/analysis/polymeteo_city_decision_grade.md"),
        summary_csv_path=Path("reports/analysis/polymeteo_city_decision_grade_summary.csv"),
        ci_csv_path=Path("reports/analysis/polymeteo_city_decision_grade_ci.csv"),
        generated_at=datetime(2026, 6, 11, 6, 0, tzinfo=timezone.utc),
    )
    assert "## Executive summary" in report
    assert "## City summary table" in report
    assert "`ready now`: **KSEA**" in report
    assert "Report MD:" in report
