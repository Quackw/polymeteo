import importlib.util
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "runtime_snapshot" / "run_live_preprint_pult_loop.py"
SPEC = importlib.util.spec_from_file_location("run_live_preprint_pult_loop", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def test_weather_failure_cannot_be_masked_by_later_green_market_steps():
    steps = [
        {"name": "refresh_weather_cycle", "status": "error"},
        {"name": "refresh_market_topology", "status": "ok"},
        {"name": "refresh_market_quotes", "status": "ok"},
    ]
    assert MODULE.aggregate_cycle_status(steps) == "degraded_weather_refresh"


def test_all_green_cycle_remains_green():
    assert MODULE.aggregate_cycle_status(
        [
            {"name": "refresh_weather_cycle", "status": "ok"},
            {"name": "refresh_market_quotes", "status": "ok"},
        ]
    ) == "ok"


def test_auxiliary_warning_is_visible_but_not_a_critical_weather_failure():
    assert MODULE.aggregate_cycle_status(
        [
            {"name": "refresh_weather_cycle", "status": "warning"},
            {"name": "refresh_market_quotes", "status": "ok"},
        ]
    ) == "warning_observation_incomplete"


def test_late_nonfatal_warning_cannot_be_masked_by_earlier_green_steps():
    assert MODULE.aggregate_cycle_status(
        [
            {"name": "refresh_weather_cycle", "status": "ok"},
            {"name": "build_project_integrity_audit", "status": "warning"},
        ]
    ) == "warning_observation_incomplete"


def test_blocking_integrity_audit_is_a_visible_warning(tmp_path):
    script = tmp_path / "block.py"
    script.write_text("raise SystemExit(2)\n", encoding="utf-8")
    step = MODULE.run_step(
        "build_project_integrity_audit", [str(script)], timeout=5
    )
    assert step["returncode"] == 2
    assert step["status"] == "warning"
