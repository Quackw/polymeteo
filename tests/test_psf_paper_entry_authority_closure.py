from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _open_paper_writers() -> set[str]:
    writers: set[str] = set()
    for directory in (ROOT / "work", ROOT / "core", ROOT / "scripts"):
        for path in directory.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            if any(
                isinstance(node, ast.Constant) and node.value == "OPEN_PAPER"
                for node in ast.walk(tree)
            ):
                writers.add(str(path.relative_to(ROOT)))
    return writers


def test_every_direct_open_paper_writer_has_a_frozen_source_authority_path() -> None:
    # Keep this list exact.  A newly added direct paper writer must declare its
    # source-authority contract here instead of silently bypassing the guard.
    assert _open_paper_writers() == {
        "work/build_station_jump_transition_lifecycle_v1.py",
        "work/build_weather_reprice_strategy_lab_v1.py",
    }

    lab = (ROOT / "work/build_weather_reprice_strategy_lab_v1.py").read_text()
    lab_service = (
        ROOT / "deploy/systemd/weather-reprice-strategy-lab-v1.service"
    ).read_text()
    assert "settlement_authority_required_for_every_new_paper_entry_v1" in lab
    assert "_source_authority_entry_gate" in lab
    assert "--source-authority" in lab_service
    assert "weather-source-authority-audit-v1.service" in lab_service

    lifecycle = (
        ROOT / "work/build_station_jump_transition_lifecycle_v1.py"
    ).read_text()
    source = (
        ROOT / "work/build_station_max_jump_forward_cohort_v1.py"
    ).read_text()
    lifecycle_service = (
        ROOT / "deploy/systemd/weather-station-jump-transition-lifecycle-v1.service"
    ).read_text()
    assert "source_receipt_integrity_not_proven" in lifecycle
    assert "source_entry_not_executable" in lifecycle
    assert "quote_outside_causal_capture_window" in source
    assert "consumer_atomic_revalidation_failed" in source
    assert "--source-state" in lifecycle_service
    assert "station_max_jump_forward_cohort_v1/state.json" in lifecycle_service


def test_psf_coherence_contract_is_physical_bucket_scoped_not_family_scoped() -> None:
    lab = (ROOT / "work/build_weather_reprice_strategy_lab_v1.py").read_text()
    assert "one_active_entry_group_per_station_date_bucket_v1" in lab
    assert "active_station_date_bucket_exposure_already_exists" in lab
    assert "def _coherent_bucket_exposure_key" in lab
