from __future__ import annotations

import importlib.util
import json
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("remote_edge", ROOT / "scripts" / "remote_shadow_edge_lab_v1.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)

SERVER174_IDENTITY = (
    ROOT / "config" / "server174_edge_lab_remote_compute_identity_v1.json"
)


def unit(name: str) -> str:
    return (ROOT / "deploy" / "systemd" / name).read_text(encoding="utf-8")


def tmpfiles(name: str) -> str:
    return (ROOT / "deploy" / "tmpfiles.d" / name).read_text(encoding="utf-8")


def test_request_is_bounded_and_hashes_every_member(tmp_path: Path) -> None:
    repo = tmp_path / "repo"; outputs = tmp_path / "outputs"
    for relative in MODULE.CODE_FILES:
        path = repo / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(relative, encoding="utf-8")
    (outputs / "temperature_ladder_books").mkdir(parents=True)
    (outputs / "edge_lab_state.json").write_text('{"schema_version":"edge_lab_state_v2"}\n', encoding="utf-8")
    day = "2026-08-28"
    (outputs / "temperature_ladder_books" / f"books_{day}.jsonl").write_bytes(b'{"row":1}\n')
    archive = tmp_path / "request.tar.gz"
    result = MODULE.build_request(repo, outputs, archive, now=datetime(2026, 8, 28, tzinfo=timezone.utc))
    assert result["safety"] == MODULE.SAFETY
    with tarfile.open(archive, "r:gz") as bundle:
        request = json.load(bundle.extractfile("request.json"))
    assert request["request_id"] == result["request_id"]
    assert any(row["path"].endswith(f"books_{day}.jsonl") for row in request["files"])


def test_extract_rejects_hash_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "bad.tar.gz"
    request = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "safety": MODULE.SAFETY, "files": [{"path": "inputs/a", "bytes": 1, "sha256": "0" * 64}]}
    request["request_id"] = MODULE.sha256_bytes(json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    with tarfile.open(archive, "w:gz") as bundle:
        for name, data in (("inputs/a", b"x"), ("request.json", json.dumps(request).encode())):
            info = tarfile.TarInfo(name); info.size = len(data); bundle.addfile(info, __import__("io").BytesIO(data))
    try:
        MODULE._extract_verified(archive, tmp_path / "out")
    except ValueError as exc:
        assert "HASH_MISMATCH" in str(exc)
    else:
        raise AssertionError("hash mismatch must fail closed")


def test_extract_rejects_request_identity_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "bad-id.tar.gz"
    request = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "safety": MODULE.SAFETY, "files": [], "request_id": "wrong"}
    data = json.dumps(request).encode()
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("request.json"); info.size = len(data); bundle.addfile(info, __import__("io").BytesIO(data))
    try:
        MODULE._extract_verified(archive, tmp_path / "out")
    except ValueError as exc:
        assert "REQUEST_ID_MISMATCH" in str(exc)
    else:
        raise AssertionError("request identity mismatch must fail closed")


def test_result_contract_rejects_non_shadow_output(tmp_path: Path) -> None:
    (tmp_path / "edge_lab_state.json").write_text(json.dumps({"shadow_only": True}), encoding="utf-8")
    (tmp_path / "EDGE_LAB.json").write_text(json.dumps({"summary": {"shadow_only": False}}), encoding="utf-8")
    try:
        MODULE.verify_result_contract(tmp_path)
    except ValueError as exc:
        assert "RESULT_NOT_SHADOW_ONLY" in str(exc)
    else:
        raise AssertionError("non-shadow output must fail closed before publication")


def test_publish_keeps_server68_as_only_canonical_writer(tmp_path: Path) -> None:
    root = tmp_path / "staging"; canonical = tmp_path / "outputs"; generation = "edge-lab-abc"
    source = root / "generations" / generation; source.mkdir(parents=True)
    (source / "edge_lab_state.json").write_text(json.dumps({"shadow_only": True}), encoding="utf-8")
    (source / "EDGE_LAB.json").write_text(json.dumps({"summary": {"shadow_only": True}}), encoding="utf-8")
    (source / "EDGE_LAB.md").write_text("shadow", encoding="utf-8")
    (source / "edge_lab_events_v2.jsonl").write_text(json.dumps({"opportunity_id": "one"}) + "\n", encoding="utf-8")
    files = []
    for name in MODULE.RESULT_FILES:
        path = source / name
        files.append(
            {
                "path": f"edge_lab_remote_v1/generations/{generation}/{name}",
                "name": name,
                "bytes": path.stat().st_size,
                "sha256": MODULE.sha256_file(path),
            }
        )
    manifest = {
        "schema_version": MODULE.SCHEMA,
        "task": MODULE.TASK,
        "status": "ready",
        "generation": generation,
        "request_id": "r",
        "files": files,
        "safety": MODULE.SAFETY,
        "result_contract": MODULE.RESULT_CONTRACT,
    }
    first = MODULE.publish(root, canonical, manifest)
    second = MODULE.publish(root, canonical, manifest)
    assert first["events_appended"] == 1
    assert second["events_appended"] == 0
    assert second["status"] == "unchanged"
    assert len((canonical / "edge_lab_events_v2.jsonl").read_text().splitlines()) == 1


def test_publish_rejects_tampered_staged_file(tmp_path: Path) -> None:
    root = tmp_path / "staging"; canonical = tmp_path / "outputs"; generation = "edge-lab-abc"
    source = root / "generations" / generation; source.mkdir(parents=True)
    payloads = {
        "edge_lab_state.json": json.dumps({"shadow_only": True}),
        "EDGE_LAB.json": json.dumps({"summary": {"shadow_only": True}}),
        "EDGE_LAB.md": "shadow",
    }
    files = []
    for name, payload in payloads.items():
        path = source / name; path.write_text(payload, encoding="utf-8")
        files.append({"path": f"edge_lab_remote_v1/generations/{generation}/{name}", "name": name, "bytes": path.stat().st_size, "sha256": MODULE.sha256_file(path)})
    manifest = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "status": "ready", "generation": generation, "request_id": "r", "files": files, "safety": MODULE.SAFETY, "result_contract": MODULE.RESULT_CONTRACT}
    (source / "EDGE_LAB.md").write_text("tampered", encoding="utf-8")
    try:
        MODULE.publish(root, canonical, manifest)
    except ValueError as exc:
        assert "PUBLISH_HASH_MISMATCH" in str(exc)
    else:
        raise AssertionError("tampered staged output must fail closed")


def test_publish_detects_second_writer_after_receipt(tmp_path: Path) -> None:
    root = tmp_path / "staging"; canonical = tmp_path / "outputs"; generation = "edge-lab-abc"
    source = root / "generations" / generation; source.mkdir(parents=True)
    payloads = {"edge_lab_state.json": json.dumps({"shadow_only": True}), "EDGE_LAB.json": json.dumps({"summary": {"shadow_only": True}}), "EDGE_LAB.md": "shadow"}
    files = []
    for name, payload in payloads.items():
        path = source / name; path.write_text(payload, encoding="utf-8")
        files.append({"path": f"edge_lab_remote_v1/generations/{generation}/{name}", "name": name, "bytes": path.stat().st_size, "sha256": MODULE.sha256_file(path)})
    manifest = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "status": "ready", "generation": generation, "request_id": "r", "files": files, "safety": MODULE.SAFETY, "result_contract": MODULE.RESULT_CONTRACT}
    MODULE.publish(root, canonical, manifest)
    (canonical / "EDGE_LAB.md").write_text("other writer", encoding="utf-8")
    try:
        MODULE.publish(root, canonical, manifest)
    except ValueError as exc:
        assert "CANONICAL_CHANGED_AFTER_PUBLISH" in str(exc)
    else:
        raise AssertionError("a second canonical writer must be detected")


def test_compute_reuses_verified_identical_request(tmp_path: Path) -> None:
    repo = tmp_path / "repo"; outputs = tmp_path / "outputs"
    for relative in MODULE.CODE_FILES:
        path = repo / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(relative, encoding="utf-8")
    archive = tmp_path / "request.tar.gz"
    request = MODULE.build_request(repo, outputs, archive, now=datetime.now(timezone.utc))
    publish_root = tmp_path / "app" / "edge_lab_remote_v1"
    generation = f"edge-lab-{request['request_id'][:24]}"
    files = []
    for name in MODULE.RESULT_FILES:
        path = publish_root / "generations" / generation / name
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(name, encoding="utf-8")
        files.append({"path": f"edge_lab_remote_v1/generations/{generation}/{name}", "name": name, "bytes": path.stat().st_size, "sha256": MODULE.sha256_file(path)})
    ready = tmp_path / "ready.json"
    ready.write_text(json.dumps({"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "status": "ready", "generation": generation, "request_id": request["request_id"], "completed_at_utc": datetime.now(timezone.utc).isoformat(), "files": files, "safety": MODULE.SAFETY, "result_contract": MODULE.RESULT_CONTRACT}), encoding="utf-8")
    result = MODULE.compute(archive, publish_root, ready, tmp_path / "runtime")
    assert result["status"] == "unchanged"


def test_pull_rejects_result_for_another_request(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"; outputs = tmp_path / "outputs"
    for relative in MODULE.CODE_FILES:
        path = repo / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(relative, encoding="utf-8")
    archive = tmp_path / "request.tar.gz"
    MODULE.build_request(repo, outputs, archive, now=datetime.now(timezone.utc))
    remote = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "status": "ready", "generation": "edge-lab-other", "request_id": "other", "completed_at_utc": datetime.now(timezone.utc).isoformat(), "files": [], "safety": MODULE.SAFETY, "result_contract": MODULE.RESULT_CONTRACT}

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(remote), stderr="")

    monkeypatch.setattr(MODULE.subprocess, "run", fake_run)
    try:
        MODULE.pull("host", "user", tmp_path / "key", tmp_path / "known", "/app", "/ready", tmp_path / "local", expected_request_archive=archive)
    except ValueError as exc:
        assert "REQUEST_ID_MISMATCH" in str(exc)
    else:
        raise AssertionError("a result for another immutable request must fail closed")


def test_pull_rejects_stale_result(tmp_path: Path, monkeypatch) -> None:
    old = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat()
    remote = {"schema_version": MODULE.SCHEMA, "task": MODULE.TASK, "status": "ready", "generation": "edge-lab-old", "request_id": "old", "completed_at_utc": old, "files": [], "safety": MODULE.SAFETY, "result_contract": MODULE.RESULT_CONTRACT}

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(remote), stderr="")

    monkeypatch.setattr(MODULE.subprocess, "run", fake_run)
    try:
        MODULE.pull("host", "user", tmp_path / "key", tmp_path / "known", "/app", "/ready", tmp_path / "local", max_age_seconds=600)
    except ValueError as exc:
        assert "REMOTE_RESULT_STALE" in str(exc)
    else:
        raise AssertionError("a stale result must fail closed")


def test_scheduled_remote_pipeline_has_three_phases_and_server68_only_publish() -> None:
    request_service = unit("weather-edge-lab-remote-request-v1.service")
    compute_service = unit("polymeteo-edge-lab-remote-compute-v1.service")
    pull_service = unit("weather-edge-lab-remote-pull-v1.service")
    assert " request " in request_service and "--push-path /srv/weather-compute/incoming/edge_lab_remote_v1/request.tar.gz" in request_service
    assert "User=weather_compute" in compute_service and " compute " in compute_service
    assert " pull " in pull_service and "--expected-request-archive" in pull_service
    assert "--canonical-outputs /opt/weather-hunt/new-chat/outputs" in pull_service
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/edge_lab_remote_v1/staging /opt/weather-hunt/new-chat/outputs" in pull_service
    assert "--canonical-outputs" not in compute_service


def test_scheduled_canary_phases_do_not_overlap() -> None:
    assert "OnCalendar=*:21,51" in unit("weather-edge-lab-remote-request-v1.timer")
    assert "OnCalendar=*:23,53" in unit("polymeteo-edge-lab-remote-compute-v1.timer")
    assert "OnCalendar=*:25,55" in unit("weather-edge-lab-remote-pull-v1.timer")


def test_server174_identity_manifest_covers_compute_runtime() -> None:
    manifest = json.loads(SERVER174_IDENTITY.read_text(encoding="utf-8"))
    entries = {row["path"]: row for row in manifest["entries"]}

    assert manifest["mode"] == "shadow_compute_canonical"
    assert manifest["activation_boundary"] == MODULE.BOUNDARY
    assert manifest["safety"]["decision_influence"] is False
    assert set(entries) == {
        "scripts/remote_shadow_edge_lab_v1.py",
        "deploy/systemd/polymeteo-edge-lab-remote-compute-v1.service",
        "deploy/systemd/polymeteo-edge-lab-remote-compute-v1.timer",
        "deploy/tmpfiles.d/polymeteo-edge-lab-remote-compute-v1.conf",
    }
    for relative, row in entries.items():
        assert MODULE.sha256_file(ROOT / relative) == row["sha256"]
        assert row["installed_path"].startswith(
            ("/opt/polymeteo_executor/", "/etc/systemd/system/", "/etc/tmpfiles.d/")
        )


def test_tmpfiles_contracts_precreate_only_edge_lab_runtime_paths() -> None:
    server68 = tmpfiles("weather-edge-lab-remote-staging-v1.conf")
    server174 = tmpfiles("polymeteo-edge-lab-remote-compute-v1.conf")

    assert "/outputs/edge_lab_remote_v1 0750 502 50" in server68
    assert "/outputs/edge_lab_remote_v1/staging 0750 502 50" in server68
    assert "/runtime/edge_lab_remote_v1 0750 weather_compute weather_compute" in server174
    assert "/app/edge_lab_remote_v1 0750 weather_compute weather_compute" in server174
    assert "outputs/edge_lab_state.json" not in server68
    assert "/opt/weather-hunt" not in server174
