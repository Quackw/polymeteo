from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load_runtime_module(filename: str):
    path = ROOT / "runtime_snapshot" / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "filename",
    [
        "run_live_preprint_pult_loop.py",
        "run_hot_city_watch_loop.py",
    ],
)
def test_project_integrity_timeout_is_degraded_not_fatal(monkeypatch, filename: str) -> None:
    module = load_runtime_module(filename)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(module.subprocess, "run", timeout)

    result = module.run_step(
        "build_project_integrity_audit",
        ["/unused/audit.py"],
        timeout=60,
    )

    expected = "warning" if filename == "run_live_preprint_pult_loop.py" else "degraded"
    assert result["status"] == expected
    assert result["returncode"] is None


@pytest.mark.parametrize(
    "filename",
    [
        "run_live_preprint_pult_loop.py",
        "run_hot_city_watch_loop.py",
    ],
)
def test_unknown_step_timeout_remains_fatal(monkeypatch, filename: str) -> None:
    module = load_runtime_module(filename)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(module.subprocess, "run", timeout)

    result = module.run_step("unknown_required_step", ["/unused/required.py"], timeout=30)

    assert result["status"] == "error"
    assert result["returncode"] is None


def test_profit_protection_timeout_is_visible_without_restarting_weather(
    monkeypatch,
) -> None:
    module = load_runtime_module("run_live_preprint_pult_loop.py")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(module.subprocess, "run", timeout)

    result = module.run_step(
        "build_profit_protection_exit_sim",
        ["/unused/derived_exit_sim.py"],
        timeout=30,
    )

    assert result["status"] == "warning"
    assert result["returncode"] is None
    assert "TimeoutExpired" in result["stderr_tail"]
    assert module.aggregate_cycle_status([result]) == "warning_observation_incomplete"


def test_integrity_warning_is_not_mislabelled_as_observation_gap() -> None:
    module = load_runtime_module("run_live_preprint_pult_loop.py")
    status = module.aggregate_cycle_status([
        {"name": "build_project_integrity_audit", "status": "warning"},
    ])

    assert status == "warning_integrity_incomplete"


def test_hot_loop_never_calls_blocking_integrity_result_ok(monkeypatch) -> None:
    module = load_runtime_module("run_hot_city_watch_loop.py")
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 2, "", ""),
    )

    result = module.run_step(
        "build_project_integrity_audit", ["/unused/audit.py"], timeout=60,
    )

    assert result["status"] == "degraded"
    assert result["returncode"] == 2
