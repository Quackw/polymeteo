from __future__ import annotations

import json
from pathlib import Path

import pytest

from deploy.bin import pull_executor_state as mod


ROOT = Path(__file__).resolve().parents[1]


def test_executor_target_comes_from_canonical_registry() -> None:
    target = mod.executor_target(ROOT / "config/runtime_hosts.json")

    assert target["ssh_host"] == "174.138.0.113"
    assert target["runtime_path"] == "/opt/polymeteo_executor"
    assert "executor_runtime_state" in target["authoritative_surfaces"]


def test_executor_target_rejects_pnl_server_substitution(tmp_path: Path) -> None:
    registry = json.loads((ROOT / "config/runtime_hosts.json").read_text())
    registry["report_routes"]["executor_health"]["target"] = "server68"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")

    with pytest.raises(ValueError, match="authority mismatch"):
        mod.executor_target(path)
