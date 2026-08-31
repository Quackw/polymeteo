from __future__ import annotations

import json
import hashlib
from pathlib import Path

from scripts.prune_source_lead_generations_v1 import apply_plan, build_plan


def test_retention_keeps_latest_and_ready_and_removes_only_planned(tmp_path: Path) -> None:
    root = tmp_path / "generations"
    root.mkdir()
    for index in range(5):
        generation = root / f"source-lead-{index}"
        generation.mkdir()
        (generation / "result.json").write_text(str(index))
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"generation": "source-lead-4"}))

    plan = build_plan(root, ready, keep=2)
    assert plan["kept_generations"] == ["source-lead-3", "source-lead-4"]
    assert [Path(row["path"]).name for row in plan["delete"]] == [
        "source-lead-0",
        "source-lead-1",
        "source-lead-2",
    ]
    apply_plan(plan)
    assert sorted(path.name for path in root.iterdir()) == [
        "source-lead-3",
        "source-lead-4",
    ]


def test_retention_rejects_missing_ready_generation(tmp_path: Path) -> None:
    root = tmp_path / "generations"
    root.mkdir()
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"generation": "source-lead-missing"}))
    try:
        build_plan(root, ready, keep=2)
    except ValueError as exc:
        assert str(exc) == "SOURCE_LEAD_READY_GENERATION_MISSING"
    else:
        raise AssertionError("missing ready generation was accepted")


def test_systemd_retention_is_low_priority_and_bounded() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root / "deploy/systemd/polymeteo-source-lead-generation-retention-v1.service"
    ).read_text(encoding="utf-8")
    timer = (
        root / "deploy/systemd/polymeteo-source-lead-generation-retention-v1.timer"
    ).read_text(encoding="utf-8")
    assert "--keep 30 --apply" in service
    assert "User=root" in service
    assert "Nice=19" in service
    assert "IOSchedulingClass=idle" in service
    assert "CPUQuota=20%" in service
    assert "OnCalendar=*-*-* *:10,40:00" in timer


def test_server174_identity_manifest_covers_retention_runtime() -> None:
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads(
        (root / "config/server174_source_lead_generation_retention_identity_v1.json")
        .read_text(encoding="utf-8")
    )
    assert manifest["schema_version"] == "runtime_code_identity_manifest_v1"
    assert manifest["safety"]["decision_influence"] is False
    for row in manifest["entries"]:
        assert hashlib.sha256((root / row["path"]).read_bytes()).hexdigest() == row["sha256"]
