from __future__ import annotations

import json
from pathlib import Path

from scripts.prune_edge_lab_generations_v1 import apply_plan, build_plan, main


def test_retention_keeps_latest_and_ready_and_removes_only_planned(tmp_path: Path) -> None:
    root = tmp_path / "generations"
    root.mkdir()
    for index in range(5):
        generation = root / f"edge-lab-{index}"
        generation.mkdir()
        (generation / "result.json").write_text(str(index))
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"generation": "edge-lab-4"}))

    plan = build_plan(root, ready, keep=2)
    assert plan["kept_generations"] == ["edge-lab-3", "edge-lab-4"]
    assert [Path(row["path"]).name for row in plan["delete"]] == [
        "edge-lab-0", "edge-lab-1", "edge-lab-2",
    ]
    apply_plan(plan)
    assert sorted(path.name for path in root.iterdir()) == ["edge-lab-3", "edge-lab-4"]


def test_retention_rejects_missing_ready_generation(tmp_path: Path) -> None:
    root = tmp_path / "generations"
    root.mkdir()
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"generation": "edge-lab-missing"}))
    try:
        build_plan(root, ready, keep=2)
    except ValueError as exc:
        assert str(exc) == "EDGE_LAB_READY_GENERATION_MISSING"
    else:
        raise AssertionError("missing ready generation was accepted")


def test_dry_run_receipt_is_explicit(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "generations"
    root.mkdir()
    for index in range(3):
        generation = root / f"edge-lab-{index}"
        generation.mkdir()
        (generation / "result.json").write_text(str(index))
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"generation": "edge-lab-2"}))
    receipt = tmp_path / "receipt.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "prune_edge_lab_generations_v1.py",
            "--root", str(root),
            "--ready", str(ready),
            "--receipt", str(receipt),
            "--keep", "2",
        ],
    )
    assert main() == 0
    assert json.loads(receipt.read_text())["status"] == "DRY_RUN"
    assert len(list(root.iterdir())) == 3
