from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_server174_edge_lab_retention_is_bounded_and_low_priority() -> None:
    service = (
        ROOT / "deploy/systemd/polymeteo-edge-lab-generation-retention-v1.service"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/polymeteo-edge-lab-generation-retention-v1.timer"
    ).read_text(encoding="utf-8")
    assert "prune_edge_lab_generations_v1.py" in service
    assert "--keep 8 --apply" in service
    assert "User=root" in service
    assert "Nice=19" in service
    assert "IOSchedulingClass=idle" in service
    assert "CPUQuota=20%" in service
    assert "MemoryMax=128M" in service
    assert "OnCalendar=*-*-* *:00,30:00" in timer


def test_server174_edge_lab_identity_manifest_covers_retention_runtime() -> None:
    manifest = json.loads(
        (ROOT / "config/server174_edge_lab_generation_retention_identity_v1.json")
        .read_text(encoding="utf-8")
    )
    assert manifest["schema_version"] == "runtime_code_identity_manifest_v1"
    assert manifest["safety"]["decision_influence"] is False
    for row in manifest["entries"]:
        actual = hashlib.sha256((ROOT / row["path"]).read_bytes()).hexdigest()
        assert actual == row["sha256"]


def test_latency_boundary_tracks_direct_server68_intake() -> None:
    boundary = json.loads(
        (ROOT / "config/transition_v2_canary1_forward_boundary_v1.json")
        .read_text(encoding="utf-8")
    )["causal_latency_evaluation_boundary"]
    assert boundary["boundary_id"] == (
        "SERVER68_NOAA_DIRECT_CRITICAL_INTAKE_V1_20260830T093645Z"
    )
    assert boundary["activated_at_utc"] == "2026-08-30T09:36:45Z"
    assert boundary["historical_breaches_preserved"] is True
    assert boundary["change_scope"] == "EVIDENCE_EVALUATION_ONLY"
