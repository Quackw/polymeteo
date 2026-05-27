from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from scripts.nightly_model_weight_refresh import refresh_status, run_nightly_model_weight_refresh


def test_refresh_status_passes_when_all_runtime_cities_are_weighted() -> None:
    status, blockers, warnings = refresh_status(
        {"status": "weights_ready"},
        {
            "summary": {
                "runtime_city_count": 24,
                "dynamic_weighted_cities": 24,
                "dynamic_fallback_cities": 0,
                "dynamic_missing_cities": 0,
                "runtime_stale_cities": 0,
            }
        },
    )

    assert status == "pass"
    assert blockers == []
    assert warnings == []


def test_refresh_status_blocks_missing_but_warns_on_fallback_weights() -> None:
    status, blockers, warnings = refresh_status(
        {"status": "weights_ready"},
        {
            "summary": {
                "runtime_city_count": 24,
                "dynamic_weighted_cities": 22,
                "dynamic_fallback_cities": 1,
                "dynamic_missing_cities": 1,
                "runtime_stale_cities": 0,
            }
        },
    )

    assert status == "block"
    assert "dynamic_weights_missing:1" in blockers
    assert "dynamic_weights_fallback:1" in warnings
    assert "dynamic_weight_coverage_incomplete:23/24" in blockers


def test_nightly_refresh_writes_contract_report(tmp_path: Path) -> None:
    with patch(
        "scripts.nightly_model_weight_refresh.run_model_weight_recalibration",
        return_value={"status": "weights_ready", "report_path": str(tmp_path / "recalibration.json")},
    ), patch(
        "scripts.nightly_model_weight_refresh.run_ensemble_operator_audit",
        return_value={
            "summary": {
                "runtime_city_count": 1,
                "dynamic_weighted_cities": 1,
                "dynamic_fallback_cities": 0,
                "dynamic_missing_cities": 0,
                "runtime_stale_cities": 0,
            }
        },
    ):
        payload = run_nightly_model_weight_refresh(
            output_json=tmp_path / "refresh.json",
            output_md=tmp_path / "refresh.md",
        )

    assert payload["status"] == "pass"
    assert (tmp_path / "refresh.json").exists()
    assert "Nightly Model Weight Refresh" in (tmp_path / "refresh.md").read_text(encoding="utf-8")
