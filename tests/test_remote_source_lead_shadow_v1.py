from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import remote_source_lead_shadow_v1 as remote


def fixture(tmp_path: Path) -> tuple[Path, dict[str, Path]]:
    repo = tmp_path / "repo"
    for relative in remote.CODE_FILES:
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relative}\n", encoding="utf-8")
    inputs = {}
    for name in remote.INPUT_NAMES:
        path = tmp_path / name
        if name == "source_lead_state.json":
            value = {"schema_version": "source_lead_shadow_state_v1"}
            path.write_text(json.dumps(value), encoding="utf-8")
        elif name.endswith(".json"):
            path.write_text("{}\n", encoding="utf-8")
        else:
            path.write_text("\n", encoding="utf-8")
        inputs[name] = path
    return repo, inputs


def test_request_is_immutable_and_tamper_fails_closed(tmp_path: Path) -> None:
    repo, inputs = fixture(tmp_path)
    archive = tmp_path / "request.tar.gz"
    result = remote.build_request(
        repo, archive, inputs, now=datetime(2026, 8, 28, tzinfo=timezone.utc)
    )
    extracted = tmp_path / "extracted"
    manifest = remote.extract_verified(archive, extracted)
    assert manifest["request_id"] == result["request_id"]
    assert manifest["safety"]["canonical_state_write_allowed"] is False
    assert (extracted / "inputs/divergence_state.json").is_file()

    raw = bytearray(archive.read_bytes())
    raw[len(raw) // 2] ^= 1
    damaged = tmp_path / "damaged.tar.gz"
    damaged.write_bytes(raw)
    with pytest.raises(Exception):
        remote.extract_verified(damaged, tmp_path / "bad")


def test_compute_and_verify_are_staging_only(tmp_path: Path, monkeypatch) -> None:
    repo, inputs = fixture(tmp_path)
    archive = tmp_path / "request.tar.gz"
    request = remote.build_request(repo, archive, inputs)

    def fake_run(command, **_kwargs):
        def value(flag: str) -> Path:
            return Path(command[command.index(flag) + 1])

        state = value("--state")
        state.write_text(json.dumps({"schema_version": "source_lead_shadow_state_v1"}), encoding="utf-8")
        value("--receipt-journal").write_text("", encoding="utf-8")
        value("--lifecycle-journal").write_text("", encoding="utf-8")
        value("--report").write_text(json.dumps({
            "schema_version": "source_lead_shadow_report_v1",
            "pnl_double_counted": 0,
        }), encoding="utf-8")
        value("--daily-report").write_text("# staging\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(remote.subprocess, "run", fake_run)
    publish = tmp_path / "publish/source_lead_remote_canary_v1"
    ready = tmp_path / "ready.json"
    result = remote.compute(archive, publish, ready, tmp_path / "runtime")
    assert result["request_id"] == request["request_id"]
    assert result["safety"]["paper_entry_allowed"] is False

    receipt = remote.verify_result(ready, publish, archive)
    assert receipt["canonical_publish"] is False
    assert receipt["safety"]["orders_allowed"] is False


def test_verify_rejects_wrong_request(tmp_path: Path, monkeypatch) -> None:
    repo, inputs = fixture(tmp_path)
    archive = tmp_path / "request.tar.gz"
    remote.build_request(repo, archive, inputs)

    def fake_run(command, **_kwargs):
        for flag, body in (
            ("--state", {"schema_version": "source_lead_shadow_state_v1"}),
            ("--report", {"schema_version": "source_lead_shadow_report_v1", "pnl_double_counted": 0}),
        ):
            Path(command[command.index(flag) + 1]).write_text(json.dumps(body), encoding="utf-8")
        Path(command[command.index("--receipt-journal") + 1]).write_text("", encoding="utf-8")
        Path(command[command.index("--lifecycle-journal") + 1]).write_text("", encoding="utf-8")
        Path(command[command.index("--daily-report") + 1]).write_text("", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(remote.subprocess, "run", fake_run)
    publish = tmp_path / "publish/source_lead_remote_canary_v1"
    ready = tmp_path / "ready.json"
    remote.compute(archive, publish, ready, tmp_path / "runtime")
    manifest = json.loads(ready.read_text())
    manifest["request_id"] = "wrong"
    ready.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="REMOTE_RESULT_MANIFEST_INVALID"):
        remote.verify_result(ready, publish, archive)


def test_server68_publish_is_hash_checked_and_idempotent(tmp_path: Path) -> None:
    local = tmp_path / "staging"
    generation = "source-lead-test-generation"
    source = local / "generations" / generation
    source.mkdir(parents=True)
    payloads = {
        "state.json": json.dumps({"schema_version": "source_lead_shadow_state_v1"}),
        "receipts.jsonl": '{"receipt_id":"one"}\n',
        "lifecycle.jsonl": '{"event_id":"one"}\n',
        "latest.json": json.dumps({
            "schema_version": "source_lead_shadow_report_v1", "pnl_double_counted": 0,
        }),
        "daily_latest.md": "# current\n",
    }
    files = []
    for name, body in payloads.items():
        path = source / name
        path.write_text(body, encoding="utf-8")
        files.append({
            "name": name,
            "path": f"source_lead_remote_canary_v1/generations/{generation}/{name}",
            "bytes": path.stat().st_size,
            "sha256": remote.sha256_file(path),
        })
    manifest = {
        "schema_version": remote.SCHEMA, "task": remote.TASK, "status": "ready",
        "generation": generation, "request_id": "request-one",
        "safety": dict(remote.SAFETY), "files": files,
    }
    state_root = tmp_path / "canonical-state"
    report_root = tmp_path / "canonical-report"
    first = remote.publish(local, state_root, report_root, manifest)
    second = remote.publish(local, state_root, report_root, manifest)
    assert first["status"] == "published"
    assert first["publish_safety"]["server68_only"] is True
    assert second["status"] == "unchanged"
    assert (state_root / "receipts.jsonl").read_text().count("receipt_id") == 1
    assert (state_root / "lifecycle.jsonl").read_text().count("event_id") == 1
    assert json.loads((state_root / "state.json").read_text())["schema_version"] == \
        "source_lead_shadow_state_v1"
