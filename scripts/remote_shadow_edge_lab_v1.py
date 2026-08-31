#!/usr/bin/env python3
"""Move Edge Lab compute off Server68 without moving its canonical state.

The request is an immutable tar.gz containing bounded book tails, the prior
shadow state and the exact Python sources used for the calculation. Server174
only computes and publishes a checksum manifest. Server68 validates that
manifest and remains the sole writer of the canonical Edge Lab outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


SCHEMA = "remote_shadow_edge_lab_v1"
TASK = "edge_lab_remote_v1"
BOUNDARY = "EDGE_LAB_REMOTE_CANONICAL_V1_20260828T110000Z"
FAIL_OPEN_BOUNDARY = "EDGE_LAB_FAIL_OPEN_V1_20260830T065534Z"
TAIL_BYTES = 16 * 1024 * 1024
RESULT_FILES = ("edge_lab_state.json", "EDGE_LAB.json", "EDGE_LAB.md", "edge_lab_events_v2.jsonl")
CODE_FILES = (
    "work/build_edge_lab.py",
    "work/build_trajectory_edge_radar.py",
    "work/build_weatherbuck.py",
    "work/build_three_bucket_ladder.py",
    "work/pair_settlement.py",
    "work/settlement_guard.py",
    "work/temperature_units.py",
    "work/wu_registry.py",
    "core/market_source_passports.py",
)
SAFETY = {
    "shadow_only": True,
    "decision_influence": False,
    "paper_entry_allowed": False,
    "pnl_accounting_influence": False,
    "live_trading_allowed": False,
    "orders_allowed": False,
    "risk_influence": False,
    "telegram_influence": False,
}
RESULT_CONTRACT = {
    "state_shadow_only": True,
    "report_shadow_only": True,
}
FAIL_OPEN_EXIT_STATUS = 20


class TransportExhausted(RuntimeError):
    def __init__(self, label: str, attempts: int, cause: BaseException) -> None:
        self.label = label
        self.attempts = attempts
        self.cause = cause
        super().__init__(f"{label}_EXHAUSTED_AFTER_{attempts}:{type(cause).__name__}:{cause}")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def verify_result_contract(outputs: Path) -> dict[str, bool]:
    state = read_json(outputs / "edge_lab_state.json")
    state_shadow_only = state.get("shadow_only") is True
    del state
    report = read_json(outputs / "EDGE_LAB.json")
    report_shadow_only = report.get("summary", {}).get("shadow_only") is True
    del report
    result = {
        "state_shadow_only": state_shadow_only,
        "report_shadow_only": report_shadow_only,
    }
    if result != RESULT_CONTRACT:
        raise ValueError("EDGE_LAB_RESULT_NOT_SHADOW_ONLY")
    return result


def request_manifest(request_archive: Path) -> dict[str, Any]:
    """Read and validate the identity of an immutable request archive."""
    with tarfile.open(request_archive, "r:gz") as archive:
        member = archive.extractfile("request.json")
        if member is None:
            raise ValueError("REQUEST_MANIFEST_MISSING")
        manifest = json.loads(member.read())
    if manifest.get("schema_version") != SCHEMA or manifest.get("task") != TASK or manifest.get("safety") != SAFETY:
        raise ValueError("REQUEST_CONTRACT_INVALID")
    claimed_id = str(manifest.get("request_id") or "")
    core = {key: value for key, value in manifest.items() if key != "request_id"}
    actual_id = sha256_bytes(json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    if claimed_id != actual_id:
        raise ValueError("REQUEST_ID_MISMATCH")
    return manifest


def _safe_member(name: str) -> None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"UNSAFE_ARCHIVE_MEMBER:{name}")


def _add_bytes(archive: tarfile.TarFile, name: str, data: bytes) -> dict[str, Any]:
    _safe_member(name)
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o440
    info.mtime = 0
    archive.addfile(info, io.BytesIO(data))
    return {"path": name, "bytes": len(data), "sha256": sha256_bytes(data)}


def _tail(path: Path, limit: int) -> bytes:
    if not path.exists():
        return b""
    with path.open("rb") as source:
        size = path.stat().st_size
        source.seek(max(0, size - limit))
        data = source.read()
    # Edge Lab discards the first partial JSONL line when it seeks a large
    # source. Preserve the same record boundary in the bounded copy.
    if size > limit:
        newline = data.find(b"\n")
        data = data[newline + 1 :] if newline >= 0 else b""
    return data


def build_request(repo: Path, outputs: Path, destination: Path, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    core: dict[str, Any] = {
        "schema_version": SCHEMA,
        "task": TASK,
        "boundary": BOUNDARY,
        "created_at_utc": now.replace(microsecond=0).isoformat(),
        "safety": dict(SAFETY),
        "files": [],
    }
    payloads: list[tuple[str, bytes]] = []
    for relative in CODE_FILES:
        path = repo / relative
        if not path.is_file():
            raise FileNotFoundError(path)
        payloads.append((f"code/{relative}", path.read_bytes()))
    state = outputs / "edge_lab_state.json"
    payloads.append(("inputs/edge_lab_state.json", state.read_bytes() if state.exists() else b"{}\n"))
    for offset in (-1, 0, 1, 2):
        day = (now.date() + timedelta(days=offset)).isoformat()
        payloads.append((f"inputs/temperature_ladder_books/books_{day}.jsonl", _tail(outputs / "temperature_ladder_books" / f"books_{day}.jsonl", TAIL_BYTES)))
    for name, data in payloads:
        core["files"].append({"path": name, "bytes": len(data), "sha256": sha256_bytes(data)})
    request_id = sha256_bytes(json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    manifest = {**core, "request_id": request_id}
    destination.parent.mkdir(parents=True, exist_ok=True)
    incoming = destination.with_name(destination.name + ".incoming")
    with tarfile.open(incoming, "w:gz", compresslevel=6) as archive:
        for name, data in payloads:
            _add_bytes(archive, name, data)
        _add_bytes(archive, "request.json", (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
    os.replace(incoming, destination)
    return {**manifest, "archive": {"bytes": destination.stat().st_size, "sha256": sha256_file(destination)}}


def _extract_verified(request_archive: Path, workspace: Path) -> dict[str, Any]:
    with tarfile.open(request_archive, "r:gz") as archive:
        for member in archive.getmembers():
            _safe_member(member.name)
            if not member.isfile():
                raise ValueError(f"NON_FILE_ARCHIVE_MEMBER:{member.name}")
        request_member = archive.extractfile("request.json")
        if request_member is None:
            raise ValueError("REQUEST_MANIFEST_MISSING")
        manifest = json.loads(request_member.read())
        if manifest.get("schema_version") != SCHEMA or manifest.get("task") != TASK or manifest.get("safety") != SAFETY:
            raise ValueError("REQUEST_CONTRACT_INVALID")
        claimed_id = str(manifest.get("request_id") or "")
        request_core = {key: value for key, value in manifest.items() if key != "request_id"}
        actual_id = sha256_bytes(json.dumps(request_core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        if claimed_id != actual_id:
            raise ValueError("REQUEST_ID_MISMATCH")
        expected = {row["path"]: row for row in manifest.get("files") or []}
        for name, row in expected.items():
            _safe_member(name)
            handle = archive.extractfile(name)
            if handle is None:
                raise ValueError(f"REQUEST_FILE_MISSING:{name}")
            data = handle.read()
            if len(data) != int(row["bytes"]) or sha256_bytes(data) != row["sha256"]:
                raise ValueError(f"REQUEST_FILE_HASH_MISMATCH:{name}")
            target = workspace / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return manifest


def compute(request_archive: Path, publish_root: Path, ready: Path, runtime_root: Path) -> dict[str, Any]:
    expected_request = request_manifest(request_archive)
    if ready.is_file():
        previous = read_json(ready)
        if (
            previous.get("schema_version") == SCHEMA
            and previous.get("task") == TASK
            and previous.get("status") in {"ready", "unchanged"}
            and previous.get("request_id") == expected_request["request_id"]
            and previous.get("safety") == SAFETY
            and previous.get("result_contract") == RESULT_CONTRACT
        ):
            valid = bool(previous.get("files"))
            for row in previous.get("files") or []:
                result_path = publish_root.parent / str(row.get("path") or "")
                if (
                    not result_path.is_file()
                    or result_path.stat().st_size != int(row.get("bytes") or -1)
                    or sha256_file(result_path) != row.get("sha256")
                ):
                    valid = False
                    break
            if valid:
                return {**previous, "status": "unchanged"}
    runtime_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="edge-lab-compute-", dir=runtime_root) as temporary:
        workspace = Path(temporary)
        request = _extract_verified(request_archive, workspace)
        outputs = workspace / "outputs"
        (outputs / "temperature_ladder_books").mkdir(parents=True, exist_ok=True)
        shutil.copy2(workspace / "inputs" / "edge_lab_state.json", outputs / "edge_lab_state.json")
        for source in (workspace / "inputs" / "temperature_ladder_books").glob("books_*.jsonl"):
            shutil.copy2(source, outputs / "temperature_ladder_books" / source.name)
        worker = workspace / "code" / "work" / "build_edge_lab.py"
        completed = subprocess.run(
            ["/usr/bin/python3", "-B", str(worker), "--outputs", str(outputs)],
            cwd=workspace / "code" / "work", text=True, capture_output=True, timeout=600,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"EDGE_LAB_WORKER_FAILED:{completed.returncode}:{(completed.stderr or completed.stdout)[-2000:]}")
        result_contract = verify_result_contract(outputs)
        generation = f"edge-lab-{request['request_id'][:24]}"
        destination = publish_root / "generations" / generation
        destination.mkdir(parents=True, exist_ok=True)
        files = []
        for name in RESULT_FILES:
            source = outputs / name
            if not source.exists():
                if name == "edge_lab_events_v2.jsonl":
                    continue
                raise ValueError(f"EDGE_LAB_RESULT_MISSING:{name}")
            target = destination / name
            incoming = target.with_name(target.name + ".incoming")
            shutil.copy2(source, incoming)
            os.replace(incoming, target)
            files.append({"path": f"edge_lab_remote_v1/generations/{generation}/{name}", "name": name, "bytes": target.stat().st_size, "sha256": sha256_file(target)})
        result = {
            "schema_version": SCHEMA, "task": TASK, "status": "ready", "generation": generation,
            "request_id": request["request_id"], "completed_at_utc": utc_now(), "files": files,
            "worker_stdout": completed.stdout[-1000:], "safety": dict(SAFETY),
            "result_contract": result_contract,
        }
        atomic_json(ready, result)
        return result


def _ssh_options(key: Path, known_hosts: Path, connect_timeout_seconds: int = 15) -> list[str]:
    return ["-i", str(key), "-o", "BatchMode=yes", "-o", f"ConnectTimeout={connect_timeout_seconds}", "-o", "ConnectionAttempts=1", "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known_hosts}"]


def _run_transport(
    command: list[str],
    *,
    label: str,
    timeout_seconds: int,
    attempts: int = 3,
    backoff_seconds: float = 1.0,
) -> subprocess.CompletedProcess[str]:
    bounded_attempts = max(1, min(3, int(attempts)))
    last_error: BaseException | None = None
    for attempt in range(1, bounded_attempts + 1):
        try:
            return subprocess.run(
                command,
                text=True,
                capture_output=True,
                check=True,
                timeout=max(1, int(timeout_seconds)),
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            last_error = exc
            if attempt < bounded_attempts and backoff_seconds > 0:
                time.sleep(backoff_seconds)
    assert last_error is not None
    raise TransportExhausted(label, bounded_attempts, last_error)


def push(
    archive: Path,
    host: str,
    user: str,
    key: Path,
    known_hosts: Path,
    remote_path: str,
    *,
    attempts: int = 3,
    backoff_seconds: float = 1.0,
    ssh_timeout_seconds: int = 30,
    scp_timeout_seconds: int = 180,
) -> None:
    options = _ssh_options(key, known_hosts, min(15, ssh_timeout_seconds))
    target = f"{user}@{host}"
    incoming = remote_path + ".incoming"
    _run_transport(["scp", "-q", *options, str(archive), f"{target}:{incoming}"], label="EDGE_LAB_REQUEST_SCP", timeout_seconds=scp_timeout_seconds, attempts=attempts, backoff_seconds=backoff_seconds)
    _run_transport(["ssh", *options, target, "mv", incoming, remote_path], label="EDGE_LAB_REQUEST_SSH", timeout_seconds=ssh_timeout_seconds, attempts=attempts, backoff_seconds=backoff_seconds)


def _manifest_rows(manifest: Mapping[str, Any], generation: str) -> dict[str, Mapping[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    for row in manifest.get("files") or []:
        name = str(row.get("name") or "")
        if name not in RESULT_FILES or name in rows:
            raise ValueError(f"REMOTE_RESULT_NAME_INVALID:{name}")
        expected = f"edge_lab_remote_v1/generations/{generation}/{name}"
        if row.get("path") != expected:
            raise ValueError(f"REMOTE_RESULT_PATH_INVALID:{name}")
        rows[name] = row
    for required in ("edge_lab_state.json", "EDGE_LAB.json", "EDGE_LAB.md"):
        if required not in rows:
            raise ValueError(f"REMOTE_RESULT_FILE_MISSING:{required}")
    return rows


def _files_match(root: Path, rows: Mapping[str, Mapping[str, Any]]) -> bool:
    return all(
        (root / name).is_file()
        and (root / name).stat().st_size == int(row.get("bytes") or -1)
        and sha256_file(root / name) == row.get("sha256")
        for name, row in rows.items()
    )


def _install_verified_generation(staged: Path, destination: Path, rows: Mapping[str, Mapping[str, Any]]) -> None:
    if not _files_match(staged, rows):
        raise ValueError("REMOTE_RESULT_STAGING_INCOMPLETE")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if _files_match(destination, rows):
            return
        quarantine = destination.with_name(destination.name + ".rejected-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        os.replace(destination, quarantine)
        try:
            os.replace(staged, destination)
        except BaseException:
            os.replace(quarantine, destination)
            raise
        return
    os.replace(staged, destination)


def pull(
    host: str,
    user: str,
    key: Path,
    known_hosts: Path,
    remote_app: str,
    remote_ready: str,
    local_generation_root: Path,
    *,
    expected_request_archive: Path | None = None,
    max_age_seconds: int = 900,
    attempts: int = 3,
    backoff_seconds: float = 1.0,
    ssh_timeout_seconds: int = 30,
    scp_timeout_seconds: int = 180,
) -> dict[str, Any]:
    options = _ssh_options(key, known_hosts, min(15, ssh_timeout_seconds))
    target = f"{user}@{host}"
    raw = _run_transport(["ssh", *options, target, "cat", remote_ready], label="EDGE_LAB_READY_SSH", timeout_seconds=ssh_timeout_seconds, attempts=attempts, backoff_seconds=backoff_seconds).stdout
    manifest = json.loads(raw)
    if (
        manifest.get("schema_version") != SCHEMA
        or manifest.get("task") != TASK
        or manifest.get("safety") != SAFETY
        or manifest.get("result_contract") != RESULT_CONTRACT
    ):
        raise ValueError("REMOTE_RESULT_MANIFEST_INVALID")
    generation = str(manifest.get("generation") or "")
    if not generation.startswith("edge-lab-") or "/" in generation:
        raise ValueError("REMOTE_RESULT_GENERATION_INVALID")
    if expected_request_archive is not None:
        expected_request = request_manifest(expected_request_archive)
        if manifest.get("request_id") != expected_request.get("request_id"):
            raise ValueError("REMOTE_RESULT_REQUEST_ID_MISMATCH")
    completed_at = datetime.fromisoformat(str(manifest.get("completed_at_utc") or "").replace("Z", "+00:00"))
    if completed_at.tzinfo is None:
        completed_at = completed_at.replace(tzinfo=timezone.utc)
    age_seconds = (datetime.now(timezone.utc) - completed_at.astimezone(timezone.utc)).total_seconds()
    if age_seconds < -60 or age_seconds > max_age_seconds:
        raise ValueError(f"REMOTE_RESULT_STALE:{age_seconds:.0f}")
    rows = _manifest_rows(manifest, generation)
    generation_parent = local_generation_root / "generations"
    generation_parent.mkdir(parents=True, exist_ok=True)
    destination = generation_parent / generation
    with tempfile.TemporaryDirectory(prefix=".edge-lab-incoming-", dir=generation_parent) as temp:
        staged_root = Path(temp)
        for name, row in rows.items():
            expected = str(row["path"])
            staged = staged_root / name
            _run_transport(["scp", "-q", *options, f"{target}:{remote_app}/{expected}", str(staged)], label=f"EDGE_LAB_RESULT_SCP:{name}", timeout_seconds=scp_timeout_seconds, attempts=attempts, backoff_seconds=backoff_seconds)
            if staged.stat().st_size != int(row["bytes"]) or sha256_file(staged) != row["sha256"]:
                raise ValueError(f"REMOTE_RESULT_HASH_MISMATCH:{name}")
        _install_verified_generation(staged_root, destination, rows)
    atomic_json(local_generation_root / "sync_status.json", {**manifest, "synced_at_utc": utc_now()})
    return manifest


def write_fail_open_health(
    path: Path,
    *,
    phase: str,
    status: str,
    result: Mapping[str, Any] | None = None,
    error: BaseException | None = None,
) -> dict[str, Any]:
    previous: dict[str, Any] = {}
    try:
        previous = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    now = datetime.now(timezone.utc)
    last_success_at = previous.get("last_success_at_utc")
    last_success_generation = previous.get("last_success_generation")
    if status == "PROVEN":
        last_success_at = utc_now()
        last_success_generation = (result or {}).get("generation") or last_success_generation
    age_seconds = None
    if last_success_at:
        try:
            parsed = datetime.fromisoformat(str(last_success_at).replace("Z", "+00:00"))
            age_seconds = max(0, int((now - parsed.astimezone(timezone.utc)).total_seconds()))
        except ValueError:
            pass
    attempts_used = error.attempts if isinstance(error, TransportExhausted) else 0
    payload = {
        "schema_version": "edge_lab_fail_open_health_v1",
        "component": "edge_lab_remote_v1",
        "fail_open_boundary": FAIL_OPEN_BOUNDARY,
        "phase": phase,
        "status": status,
        "checked_at_utc": utc_now(),
        "warning_only": True,
        "critical_path_influence": False,
        "current_good_generation_unchanged_on_error": True,
        "transport_failures": attempts_used,
        "consecutive_failed_cycles": 0 if status == "PROVEN" else int(previous.get("consecutive_failed_cycles") or 0) + 1,
        "last_success_at_utc": last_success_at,
        "last_success_generation": last_success_generation,
        "last_success_age_seconds": age_seconds,
        "error": None if error is None else f"{type(error).__name__}:{error}",
        "safety": dict(SAFETY),
    }
    atomic_json(path, payload)
    return payload


def publish(local_generation_root: Path, canonical_outputs: Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    if (
        manifest.get("schema_version") != SCHEMA
        or manifest.get("task") != TASK
        or manifest.get("status") not in {"ready", "unchanged"}
        or manifest.get("safety") != SAFETY
        or manifest.get("result_contract") != RESULT_CONTRACT
    ):
        raise ValueError("EDGE_LAB_PUBLISH_MANIFEST_INVALID")
    generation = str(manifest["generation"])
    if not generation.startswith("edge-lab-") or "/" in generation:
        raise ValueError("EDGE_LAB_PUBLISH_GENERATION_INVALID")
    source_root = local_generation_root / "generations" / generation
    rows: dict[str, Mapping[str, Any]] = {}
    for row in manifest.get("files") or []:
        name = str(row.get("name") or "")
        if name not in RESULT_FILES or name in rows:
            raise ValueError(f"EDGE_LAB_PUBLISH_FILE_INVALID:{name}")
        expected_path = f"edge_lab_remote_v1/generations/{generation}/{name}"
        if row.get("path") != expected_path:
            raise ValueError(f"EDGE_LAB_PUBLISH_PATH_INVALID:{name}")
        source = source_root / name
        if (
            not source.is_file()
            or source.stat().st_size != int(row.get("bytes") or -1)
            or sha256_file(source) != row.get("sha256")
        ):
            raise ValueError(f"EDGE_LAB_PUBLISH_HASH_MISMATCH:{name}")
        rows[name] = row
    for required in ("edge_lab_state.json", "EDGE_LAB.json", "EDGE_LAB.md"):
        if required not in rows:
            raise ValueError(f"EDGE_LAB_PUBLISH_FILE_MISSING:{required}")
    receipt_path = local_generation_root / "publish_receipt.json"
    if receipt_path.is_file():
        previous = read_json(receipt_path)
        if previous.get("generation") == generation and previous.get("request_id") == manifest.get("request_id"):
            for name in ("edge_lab_state.json", "EDGE_LAB.json", "EDGE_LAB.md"):
                canonical = canonical_outputs / name
                if not canonical.is_file() or sha256_file(canonical) != rows[name]["sha256"]:
                    raise ValueError(f"EDGE_LAB_CANONICAL_CHANGED_AFTER_PUBLISH:{name}")
            return {**previous, "status": "unchanged", "events_appended": 0}
    canonical_outputs.mkdir(parents=True, exist_ok=True)
    for name in ("edge_lab_state.json", "EDGE_LAB.json", "EDGE_LAB.md"):
        source = source_root / name
        incoming = canonical_outputs / f"{name}.incoming"
        shutil.copy2(source, incoming)
        os.replace(incoming, canonical_outputs / name)
    event_source = source_root / "edge_lab_events_v2.jsonl"
    appended = 0
    if "edge_lab_events_v2.jsonl" in rows:
        journal = canonical_outputs / "edge_lab_events_v2.jsonl"
        known: set[str] = set()
        if journal.exists():
            for line in journal.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    known.add(str(json.loads(line).get("opportunity_id") or ""))
                except json.JSONDecodeError:
                    pass
        with journal.open("a", encoding="utf-8") as output:
            for line in event_source.read_text(encoding="utf-8", errors="replace").splitlines():
                row = json.loads(line)
                identity = str(row.get("opportunity_id") or "")
                if identity and identity not in known:
                    output.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                    known.add(identity); appended += 1
    receipt = {
        "schema_version": SCHEMA,
        "status": "published",
        "generation": generation,
        "request_id": manifest["request_id"],
        "published_at_utc": utc_now(),
        "activation_boundary": BOUNDARY,
        "events_appended": appended,
        "files": [dict(rows[name]) for name in RESULT_FILES if name in rows],
        "result_contract": dict(RESULT_CONTRACT),
        "safety": dict(SAFETY),
    }
    atomic_json(receipt_path, receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    request = sub.add_parser("request")
    request.add_argument("--repo", type=Path, required=True); request.add_argument("--outputs", type=Path, required=True); request.add_argument("--archive", type=Path, required=True)
    request.add_argument("--push-host"); request.add_argument("--push-user"); request.add_argument("--push-key", type=Path); request.add_argument("--push-known-hosts", type=Path); request.add_argument("--push-path")
    request.add_argument("--attempts", type=int, default=3); request.add_argument("--backoff-seconds", type=float, default=1.0); request.add_argument("--ssh-timeout-seconds", type=int, default=30); request.add_argument("--scp-timeout-seconds", type=int, default=180)
    compute_p = sub.add_parser("compute")
    compute_p.add_argument("--archive", type=Path, required=True); compute_p.add_argument("--publish-root", type=Path, required=True); compute_p.add_argument("--ready", type=Path, required=True); compute_p.add_argument("--runtime-root", type=Path, required=True)
    pull_p = sub.add_parser("pull")
    pull_p.add_argument("--host", required=True); pull_p.add_argument("--user", required=True); pull_p.add_argument("--key", type=Path, required=True); pull_p.add_argument("--known-hosts", type=Path, required=True); pull_p.add_argument("--remote-app", required=True); pull_p.add_argument("--remote-ready", required=True); pull_p.add_argument("--local-generation-root", type=Path, required=True); pull_p.add_argument("--expected-request-archive", type=Path); pull_p.add_argument("--max-age-seconds", type=int, default=900); pull_p.add_argument("--canonical-outputs", type=Path)
    pull_p.add_argument("--attempts", type=int, default=3); pull_p.add_argument("--backoff-seconds", type=float, default=1.0); pull_p.add_argument("--ssh-timeout-seconds", type=int, default=30); pull_p.add_argument("--scp-timeout-seconds", type=int, default=180)
    args = parser.parse_args()
    if args.command == "request":
        result = build_request(args.repo, args.outputs, args.archive)
        if args.push_host:
            try:
                push(args.archive, args.push_host, args.push_user, args.push_key, args.push_known_hosts, args.push_path, attempts=args.attempts, backoff_seconds=args.backoff_seconds, ssh_timeout_seconds=args.ssh_timeout_seconds, scp_timeout_seconds=args.scp_timeout_seconds)
            except Exception as exc:
                health = write_fail_open_health(args.archive.parent / "request_transport_health.json", phase="request_push", status="BROKEN", error=exc)
                print(json.dumps(health, ensure_ascii=False, sort_keys=True))
                return FAIL_OPEN_EXIT_STATUS
            write_fail_open_health(args.archive.parent / "request_transport_health.json", phase="request_push", status="PROVEN", result=result)
    elif args.command == "compute":
        result = compute(args.archive, args.publish_root, args.ready, args.runtime_root)
    else:
        health_path = args.local_generation_root / "pull_health.json"
        try:
            result = pull(
                args.host,
                args.user,
                args.key,
                args.known_hosts,
                args.remote_app,
                args.remote_ready,
                args.local_generation_root,
                expected_request_archive=args.expected_request_archive,
                max_age_seconds=args.max_age_seconds,
                attempts=args.attempts,
                backoff_seconds=args.backoff_seconds,
                ssh_timeout_seconds=args.ssh_timeout_seconds,
                scp_timeout_seconds=args.scp_timeout_seconds,
            )
            if args.canonical_outputs:
                result = publish(args.local_generation_root, args.canonical_outputs, result)
        except Exception as exc:
            health = write_fail_open_health(health_path, phase="result_pull_publish", status="BROKEN", error=exc)
            print(json.dumps(health, ensure_ascii=False, sort_keys=True))
            return FAIL_OPEN_EXIT_STATUS
        write_fail_open_health(health_path, phase="result_pull_publish", status="PROVEN", result=result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
