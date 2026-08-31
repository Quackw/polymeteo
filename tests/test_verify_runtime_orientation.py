from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.verify_runtime_orientation import (
    build_remote_probe,
    load_registry,
    resolve_surface,
    resolve_target,
    verify_target,
)


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "runtime_hosts.json"


def test_registry_has_canonical_runtime_targets() -> None:
    registry = load_registry(REGISTRY_PATH)

    assert registry["canonical_local_repo"] == "/Users/mac/Projects/polymeteo"
    assert registry["targets"]["server68"]["ssh_host"] == "68.183.9.4"
    assert registry["targets"]["server68"]["runtime_path"] == "/opt/weather-hunt/new-chat"
    assert registry["targets"]["server68"]["active_code_path"] == "/opt/weather-hunt/new-chat"
    assert registry["targets"]["server68"]["active_code_parent"] == "/opt/weather-hunt/releases"
    assert registry["targets"]["server68"]["shared_state_paths"] == [
        "/opt/weather-hunt/state/server68",
    ]
    assert registry["targets"]["server68"]["scheduler_surfaces"] == [
        "systemd",
        "supervisor_subprocess_graph",
    ]
    assert registry["targets"]["server68"]["pnl_authority"] is True
    assert registry["report_routes"]["daily_pnl"]["target"] == "server68"
    assert registry["report_routes"]["daily_pnl"]["authority"] == "paper_strategy_state"
    assert registry["targets"]["server174"]["ssh_host"] == "174.138.0.113"
    assert registry["targets"]["server174"]["runtime_path"] == "/opt/polymeteo_executor"
    assert registry["targets"]["server174"]["active_code_path"] == "/opt/polymeteo_releases/current"
    assert registry["targets"]["server174"]["shared_state_paths"] == [
        "/opt/polymeteo_executor/data",
        "/opt/polymeteo_executor/runtime",
    ]
    assert registry["targets"]["server174"]["scheduler_surfaces"] == [
        "systemd",
        "root_crontab",
    ]
    assert registry["targets"]["server174"]["pnl_authority"] is False
    assert registry["targets"]["server174"]["authoritative_surfaces"] == [
        "executor_health",
        "shadow_compute_generation",
    ]
    assert registry["report_routes"]["executor_health"] == {
        "authority": "executor_health",
        "target": "server174",
    }
    assert "68.183.216.68" in registry["denied_hosts"]


def test_unknown_target_is_rejected() -> None:
    registry = load_registry(REGISTRY_PATH)

    with pytest.raises(ValueError, match="unknown target"):
        resolve_target(registry, "server216")


def test_daily_pnl_surface_resolves_only_to_declared_authority() -> None:
    registry = load_registry(REGISTRY_PATH)

    target, authority = resolve_surface(registry, "daily_pnl")

    assert target == "server68"
    assert authority == "paper_strategy_state"


def test_executor_health_surface_resolves_only_to_server174() -> None:
    registry = load_registry(REGISTRY_PATH)

    target, authority = resolve_surface(registry, "executor_health")

    assert target == "server174"
    assert authority == "executor_health"


def test_unknown_surface_is_rejected() -> None:
    registry = load_registry(REGISTRY_PATH)

    with pytest.raises(ValueError, match="unknown surface"):
        resolve_surface(registry, "legacy_pnl")


def test_denied_host_is_rejected() -> None:
    registry = {
        "targets": {
            "bad": {
                "ssh_host": "68.183.216.68",
                "runtime_path": "/opt/weather-hunt/new-chat",
            }
        },
        "denied_hosts": {"68.183.216.68": "wrong host"},
    }

    with pytest.raises(ValueError, match="denied host"):
        resolve_target(registry, "bad")


def test_probe_is_read_only_and_checks_required_directories() -> None:
    target = load_registry(REGISTRY_PATH)["targets"]["server68"]

    probe = build_remote_probe(target)

    assert "test -d /opt/weather-hunt/new-chat" in probe
    assert "test -d /opt/weather-hunt/new-chat/outputs" in probe
    assert "readlink -f /opt/weather-hunt/new-chat" in probe
    assert "readlink -f /opt/weather-hunt/state/server68" in probe
    assert "hostname" in probe
    assert all(word not in probe for word in (" rm ", "systemctl restart", "kill ", "reboot"))


def test_server174_probe_distinguishes_active_code_from_shared_state() -> None:
    target = load_registry(REGISTRY_PATH)["targets"]["server174"]

    probe = build_remote_probe(target)

    assert "test -d /opt/polymeteo_releases/current" in probe
    assert "readlink -f /opt/polymeteo_releases/current" in probe
    assert "readlink -f /opt/polymeteo_executor/data" in probe
    assert "readlink -f /opt/polymeteo_executor/runtime" in probe


@patch("scripts.verify_runtime_orientation.subprocess.run")
def test_verify_target_reports_confirmed_identity(mock_run) -> None:
    mock_run.return_value.returncode = 0
    mock_run.return_value.stdout = (
        "ubuntu-weather-68\n"
        "2026-07-24T11:30:00Z\n"
        "/opt/weather-hunt/new-chat\n"
        "/opt/weather-hunt/releases/20260817T2022Z\n"
        "/opt/weather-hunt/state/server68\n"
    )
    mock_run.return_value.stderr = ""
    target = load_registry(REGISTRY_PATH)["targets"]["server68"]

    result = verify_target("server68", target)

    assert result["ok"] is True
    assert result["ssh_host"] == "68.183.9.4"
    assert result["remote_hostname"] == "ubuntu-weather-68"
    assert result["confirmed_runtime_path"] == "/opt/weather-hunt/new-chat"
    assert result["resolved_active_code_path"] == "/opt/weather-hunt/releases/20260817T2022Z"
    assert result["resolved_shared_state_paths"] == [
        "/opt/weather-hunt/state/server68",
    ]
    assert result["pnl_authority"] is True


@patch("scripts.verify_runtime_orientation.subprocess.run")
def test_server174_identity_requires_resolved_release_and_shared_paths(mock_run) -> None:
    mock_run.return_value.returncode = 0
    mock_run.return_value.stdout = (
        "ubuntu-weather-174\n"
        "2026-08-27T06:50:00Z\n"
        "/opt/polymeteo_executor\n"
        "/opt/polymeteo_releases/20260812T1012Z\n"
        "/opt/polymeteo_executor/data\n"
        "/opt/polymeteo_executor/runtime\n"
    )
    mock_run.return_value.stderr = ""
    target = load_registry(REGISTRY_PATH)["targets"]["server174"]

    result = verify_target("server174", target)

    assert result["ok"] is True
    assert result["resolved_active_code_path"] == "/opt/polymeteo_releases/20260812T1012Z"
    assert result["resolved_shared_state_paths"] == [
        "/opt/polymeteo_executor/data",
        "/opt/polymeteo_executor/runtime",
    ]
    assert result["pnl_authority"] is False


@patch("scripts.verify_runtime_orientation.subprocess.run")
def test_server174_identity_rejects_release_outside_canonical_parent(mock_run) -> None:
    mock_run.return_value.returncode = 0
    mock_run.return_value.stdout = (
        "ubuntu-weather-174\n"
        "2026-08-27T06:50:00Z\n"
        "/opt/polymeteo_executor\n"
        "/tmp/unregistered-release\n"
        "/opt/polymeteo_executor/data\n"
        "/opt/polymeteo_executor/runtime\n"
    )
    mock_run.return_value.stderr = ""
    target = load_registry(REGISTRY_PATH)["targets"]["server174"]

    result = verify_target("server174", target)

    assert result["ok"] is False
