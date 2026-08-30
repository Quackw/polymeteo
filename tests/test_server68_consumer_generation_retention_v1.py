from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def unit(name: str) -> str:
    return (ROOT / "deploy/systemd" / name).read_text(encoding="utf-8")


def test_edge_lab_server68_retention_is_bounded_and_low_priority() -> None:
    service = unit("weather-edge-lab-generation-retention-v1.service")
    timer = unit("weather-edge-lab-generation-retention-v1.timer")

    assert "--keep 12 --apply" in service
    assert "prune_edge_lab_generations_v1.py" in service
    assert "staging/publish_receipt.json" in service
    assert "User=root" in service
    assert "Nice=19" in service
    assert "IOSchedulingClass=idle" in service
    assert "CPUQuota=20%" in service
    assert "OnCalendar=*-*-* *:15,45:20" in timer


def test_source_lead_server68_retention_is_bounded_and_low_priority() -> None:
    service = unit("weather-source-lead-generation-retention-observer-v1.service")
    timer = unit("weather-source-lead-generation-retention-observer-v1.timer")

    assert "--keep 30 --apply" in service
    assert "prune_source_lead_generations_v1.py" in service
    assert "staging/publish_receipt.json" in service
    assert "User=root" in service
    assert "Nice=19" in service
    assert "IOSchedulingClass=idle" in service
    assert "CPUQuota=20%" in service
    assert "OnCalendar=*-*-* *:10,40:20" in timer
