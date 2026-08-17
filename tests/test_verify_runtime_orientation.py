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
    assert registry["targets"]["server174"]["ssh_host"] == "174.138.0.113"
    assert registry["targets"]["server174"]["runtime_path"] == "/opt/polymeteo_executor"
    assert "68.183.216.68" in registry["denied_hosts"]
    assert registry["report_routes"]["daily_pnl"]["target"] == "server68"
    assert "daily_pnl" in registry["targets"]["server68"]["authoritative_surfaces"]
    assert "daily_pnl" in registry["targets"]["server174"]["non_authoritative_surfaces"]


def test_daily_pnl_surface_resolves_only_to_server68() -> None:
    registry = load_registry(REGISTRY_PATH)

    name, target, route = resolve_surface(registry, "daily_pnl")

    assert name == "server68"
    assert target["runtime_path"] == "/opt/weather-hunt/new-chat"
    assert route["authority"] == "paper_strategy_state"


def test_surface_authority_mismatch_is_rejected() -> None:
    registry = load_registry(REGISTRY_PATH)
    registry["report_routes"]["daily_pnl"]["target"] = "server174"

    with pytest.raises(ValueError, match="not authoritative"):
        resolve_surface(registry, "daily_pnl")


def test_unknown_target_is_rejected() -> None:
    registry = load_registry(REGISTRY_PATH)

    with pytest.raises(ValueError, match="unknown target"):
        resolve_target(registry, "server216")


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
    assert "hostname" in probe
    assert all(word not in probe for word in (" rm ", "systemctl restart", "kill ", "reboot"))


@patch("scripts.verify_runtime_orientation.subprocess.run")
def test_verify_target_reports_confirmed_identity(mock_run) -> None:
    mock_run.return_value.returncode = 0
    mock_run.return_value.stdout = (
        "ubuntu-weather-68\n"
        "2026-07-24T11:30:00Z\n"
        "/opt/weather-hunt/new-chat\n"
    )
    mock_run.return_value.stderr = ""
    target = load_registry(REGISTRY_PATH)["targets"]["server68"]

    result = verify_target("server68", target)

    assert result["ok"] is True
    assert result["ssh_host"] == "68.183.9.4"
    assert result["remote_hostname"] == "ubuntu-weather-68"
    assert result["confirmed_runtime_path"] == "/opt/weather-hunt/new-chat"
