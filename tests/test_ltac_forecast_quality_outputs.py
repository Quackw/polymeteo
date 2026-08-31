from __future__ import annotations

from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")

from scripts.ltac_forecast_quality_outputs import (
    write_benchmark_report,
    write_explanation_template,
    write_taxonomy_report,
)


def test_write_benchmark_report_renders_selected_variant(tmp_path: Path) -> None:
    path = tmp_path / "benchmark.md"
    benchmarks = pd.DataFrame(
        [
            {"mode": "06:00", "variant": "model_only", "mae_c": 1.1, "rmse_c": 1.3, "bias_c": 0.2, "medae_c": 1.0},
            {"mode": "06:00", "variant": "model_analog", "mae_c": 1.0, "rmse_c": 1.2, "bias_c": 0.1, "medae_c": 0.9},
        ]
    )

    write_benchmark_report(path, benchmarks, {"06:00": "model_analog"})
    text = path.read_text(encoding="utf-8")

    assert "# LTAC benchmark report" in text
    assert "Selected operational variant: `model_analog`." in text


def test_write_taxonomy_report_handles_empty_and_nonempty_cases(tmp_path: Path) -> None:
    empty_path = tmp_path / "empty.md"
    write_taxonomy_report(
        empty_path,
        pd.DataFrame(columns=["category", "n_cases", "share", "mean_error_c", "mean_abs_error_c"]),
        pd.DataFrame(),
        "tmax_c",
    )
    assert "No large-error taxonomy cases met the current threshold." in empty_path.read_text(encoding="utf-8")

    filled_path = tmp_path / "filled.md"
    taxonomy_summary = pd.DataFrame(
        [{"category": "Missed late-peak acceleration", "n_cases": 1, "share": 1.0, "mean_error_c": -2.0, "mean_abs_error_c": 2.0}]
    )
    taxonomy_cases = pd.DataFrame(
        [
            {
                "date_local": "2026-06-01",
                "category": "Missed late-peak acceleration",
                "forecast_c": 27.0,
                "tmax_c": 29.0,
                "error_c": -2.0,
                "abs_error_c": 2.0,
                "scenario_class": "advection",
            }
        ]
    )
    write_taxonomy_report(filled_path, taxonomy_summary, taxonomy_cases, "tmax_c")
    text = filled_path.read_text(encoding="utf-8")

    assert "Representative cases" in text
    # The exact, unit-bearing observation must appear once. The former
    # negative substring assertion contradicted the positive assertion below.
    assert text.count("actual `29.0°C`") == 1
    assert "forecast `27.0°C`, actual `29.0°C`" in text


def test_write_explanation_template_contains_peak_state_and_confidence(tmp_path: Path) -> None:
    path = tmp_path / "template.md"
    write_explanation_template(path)
    text = path.read_text(encoding="utf-8")

    assert "# LTAC operational explanation template" in text
    assert "5. Peak State" in text
    assert "6. Confidence" in text
