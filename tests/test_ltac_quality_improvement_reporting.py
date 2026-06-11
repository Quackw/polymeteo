from datetime import datetime
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")

from scripts.ltac_quality_improvement_reporting import (
    best_checkpoint_models,
    metric_block,
    old_peak_near_rule,
    write_explanation_template,
    write_feature_report,
)


def test_best_checkpoint_models_and_peak_rule():
    summary_df = pd.DataFrame(
        [
            {"forecast_hour_local": 6, "model": "persistence_prev_day", "mae_c": 1.1},
            {"forecast_hour_local": 9, "model": "ridge", "mae_c": 0.9},
            {"forecast_hour_local": 12, "model": "ridge", "mae_c": 0.7},
        ]
    )
    assert best_checkpoint_models(summary_df) == {6: "persistence_prev_day", 9: "ridge", 12: "ridge"}

    row = pd.Series(
        {
            "current_temp_c": 29.7,
            "max_temp_so_far_c": 29.9,
            "current_temp_trend_60m_c": 0.2,
            "current_temp_trend_30m_c": 0.1,
            "cloud_change_12_now": 0.25,
            "update_hour_local": 15,
        }
    )
    assert old_peak_near_rule(row, 30.0) is True


def test_metric_block_and_report_outputs(tmp_path: Path):
    block = metric_block([1.0, 2.0], [1.5, 2.5], to_rmse=lambda a, b: 0.5, to_bias=lambda a, b: 0.5)
    assert block["mae_c"] == 0.5
    assert block["rmse_c"] == 0.5
    assert block["bias_c"] == 0.5

    feature_report = tmp_path / "feature.md"
    explanation = tmp_path / "explanation.md"
    summary_df = pd.DataFrame(
        [
            {"forecast_hour_local": 6, "mae_c": 1.2},
            {"forecast_hour_local": 9, "mae_c": 0.9},
            {"forecast_hour_local": 12, "mae_c": 0.7},
        ]
    )
    rolling = pd.DataFrame([{"model": "current_anchor", "mae_c": 0.8}])
    write_feature_report(feature_report, summary_df, rolling, {6: 2.0, 9: 2.0, 12: 1.1})
    write_explanation_template(explanation)
    assert "LTAC feature/model update" in feature_report.read_text(encoding="utf-8")
    assert "operational explanation template" in explanation.read_text(encoding="utf-8")
