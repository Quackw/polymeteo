from __future__ import annotations

import importlib.util
import json
import subprocess
from datetime import datetime, timedelta, timezone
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


@pytest.mark.parametrize(
    "filename",
    [
        "run_live_preprint_pult_loop.py",
        "run_hot_city_watch_loop.py",
    ],
)
def test_long_lived_loop_keeps_canonical_runtime_root(
    monkeypatch, tmp_path: Path, filename: str,
) -> None:
    canonical = tmp_path / "new-chat"
    monkeypatch.setenv("WEATHER_HUNT_ROOT", str(canonical))

    module = load_runtime_module(filename)

    assert module.ROOT == canonical
    assert module.WORK == canonical / "work"
    assert module.OUT == canonical / "outputs"
    assert module.CHILD_ENV["WEATHER_HUNT_ROOT"] == str(canonical)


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


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("run_live_preprint_pult_loop.py", "warning"),
        ("run_hot_city_watch_loop.py", "degraded"),
    ],
)
def test_timing_board_timeout_is_visible_without_restarting_observers(
    monkeypatch, filename: str, expected: str,
) -> None:
    module = load_runtime_module(filename)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(module.subprocess, "run", timeout)

    result = module.run_step(
        "build_execution_timing_proof_board",
        ["/unused/derived_timing_board.py"],
        timeout=30,
    )

    assert result["status"] == expected
    assert result["returncode"] is None
    assert "TimeoutExpired" in result["stderr_tail"]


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


def test_hot_loop_recognizes_fresh_main_cycle_as_broad_owner(
    monkeypatch, tmp_path: Path,
) -> None:
    module = load_runtime_module("run_hot_city_watch_loop.py")
    monkeypatch.setattr(module, "OUT", tmp_path)
    date_str = "2026-08-07"
    (tmp_path / f"weather_live_preprint_loop_{date_str}.json").write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "status": "warning_integrity_incomplete",
            }
        ),
        encoding="utf-8",
    )

    assert module.main_cycle_has_recent_broad_coverage(date_str)


def test_hot_loop_does_not_accept_stale_main_cycle(
    monkeypatch, tmp_path: Path,
) -> None:
    module = load_runtime_module("run_hot_city_watch_loop.py")
    monkeypatch.setattr(module, "OUT", tmp_path)
    date_str = "2026-08-07"
    (tmp_path / f"weather_live_preprint_loop_{date_str}.json").write_text(
        json.dumps(
            {
                "generated_at_utc": (
                    datetime.now(timezone.utc) - timedelta(hours=1)
                ).isoformat(),
                "status": "ok",
            }
        ),
        encoding="utf-8",
    )

    assert not module.main_cycle_has_recent_broad_coverage(date_str)


def test_hot_loop_defers_at_configured_server_load(monkeypatch) -> None:
    module = load_runtime_module("run_hot_city_watch_loop.py")
    monkeypatch.setattr(module.os, "getloadavg", lambda: (2.5, 1.0, 0.5))

    assert module.server_load_is_high(2.0)
    assert not module.server_load_is_high(3.0)
