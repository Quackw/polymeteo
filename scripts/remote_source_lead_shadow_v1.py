#!/usr/bin/env python3
"""Immutable Server68 -> Server174 Source Lead shadow compute canary.

The worker may fetch fresh exact-token books, but it can only publish a
checksum-sealed shadow result.  There is deliberately no canonical publish
command: Server68 remains the sole owner of Source Lead state and all economy.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from typing import Any, Mapping


SCHEMA = "remote_source_lead_shadow_v1"
TASK = "source_lead_remote_canary_v1"
BOUNDARY = "SOURCE_LEAD_REMOTE_STAGING_CANARY_V1_20260828"
SAFETY = {
    "shadow_only": True,
    "decision_influence": False,
    "paper_entry_allowed": False,
    "canonical_state_write_allowed": False,
    "pnl_accounting_influence": False,
    "live_trading_allowed": False,
    "orders_allowed": False,
    "risk_influence": False,
    "telegram_influence": False,
}
CODE_FILES = (
    "work/run_source_lead_shadow_v1.py",
    "work/run_transition_natural_paper_lifecycle_v1.py",
    "work/run_transition_shadow_observer_v1.py",
    "core/source_lead_shadow_v1.py",
    "core/operational_edge_shadow_v1.py",
    "core/temperature_market_settlement_v1.py",
    "core/transition_natural_paper_lifecycle_v1.py",
    "core/polymeteo_stabilization_freeze_v1.py",
    "core/transition_shadow_observer_v1.py",
    "core/transition_dataset_v2.py",
    "core/degree_transition_shadow_contract.py",
    "core/paper_entry_normalization_v1.py",
    "core/transition_natural_paper_bridge_v1.py",
    "core/transition_dataset_adapters_v2.py",
    "core/transition_historical_context_v2.py",
    "core/transition_shadow_model_registry_v1.py",
    "core/transition_shadow_probability_v1.py",
    "core/transition_pnext_feature_vector_v1.py",
    "core/transition_exact_next_semantics_v1.py",
    "core/transition_market_interval_v1.py",
    "core/transition_reached_advance_v1.py",
)
INPUT_NAMES = (
    "divergence_state.json",
    "cards.jsonl",
    "model_card_state.json",
    "normal_state.json",
    "official_closeouts.json",
    "source_lead_contract.json",
    "lifecycle_contract.json",
    "source_lead_state.json",
)
RESULT_FILES = (
    "state.json",
    "receipts.jsonl",
    "lifecycle.jsonl",
    "latest.json",
    "daily_latest.md",
)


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


def canonical_id(value: Mapping[str, Any]) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(raw.encode())


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def _safe(name: str) -> None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"UNSAFE_ARCHIVE_MEMBER:{name}")


def _add(archive: tarfile.TarFile, name: str, data: bytes) -> dict[str, Any]:
    _safe(name)
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o440
    info.mtime = 0
    archive.addfile(info, io.BytesIO(data))
    return {"path": name, "bytes": len(data), "sha256": sha256_bytes(data)}


def build_request(
    repo: Path,
    destination: Path,
    inputs: Mapping[str, Path],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    if set(inputs) != set(INPUT_NAMES):
        raise ValueError("SOURCE_LEAD_REQUEST_INPUT_SET_INVALID")
    payloads: list[tuple[str, bytes]] = []
    for relative in CODE_FILES:
        source = repo / relative
        if not source.is_file():
            raise FileNotFoundError(source)
        payloads.append((f"code/{relative}", source.read_bytes()))
    for name in INPUT_NAMES:
        source = inputs[name]
        if not source.is_file():
            raise FileNotFoundError(source)
        payloads.append((f"inputs/{name}", source.read_bytes()))
    core: dict[str, Any] = {
        "schema_version": SCHEMA,
        "task": TASK,
        "boundary": BOUNDARY,
        "created_at_utc": (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat(),
        "safety": dict(SAFETY),
        "files": [
            {"path": name, "bytes": len(data), "sha256": sha256_bytes(data)}
            for name, data in payloads
        ],
    }
    manifest = {**core, "request_id": canonical_id(core)}
    destination.parent.mkdir(parents=True, exist_ok=True)
    incoming = destination.with_name(destination.name + ".incoming")
    with tarfile.open(incoming, "w:gz", compresslevel=3) as archive:
        for name, data in payloads:
            _add(archive, name, data)
        _add(archive, "request.json", (
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode())
    os.replace(incoming, destination)
    return {
        **manifest,
        "archive": {"bytes": destination.stat().st_size, "sha256": sha256_file(destination)},
    }


def extract_verified(archive_path: Path, workspace: Path) -> dict[str, Any]:
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            _safe(member.name)
            if not member.isfile():
                raise ValueError(f"NON_FILE_ARCHIVE_MEMBER:{member.name}")
        handle = archive.extractfile("request.json")
        if handle is None:
            raise ValueError("REQUEST_MANIFEST_MISSING")
        manifest = json.loads(handle.read())
        if (
            manifest.get("schema_version") != SCHEMA
            or manifest.get("task") != TASK
            or manifest.get("safety") != SAFETY
        ):
            raise ValueError("REQUEST_CONTRACT_INVALID")
        core = {key: value for key, value in manifest.items() if key != "request_id"}
        if manifest.get("request_id") != canonical_id(core):
            raise ValueError("REQUEST_ID_MISMATCH")
        expected = {str(row["path"]): row for row in manifest.get("files") or []}
        actual_names = {member.name for member in members if member.name != "request.json"}
        if actual_names != set(expected):
            raise ValueError("REQUEST_FILE_SET_MISMATCH")
        for name, row in expected.items():
            source = archive.extractfile(name)
            if source is None:
                raise ValueError(f"REQUEST_FILE_MISSING:{name}")
            data = source.read()
            if len(data) != int(row["bytes"]) or sha256_bytes(data) != row["sha256"]:
                raise ValueError(f"REQUEST_FILE_HASH_MISMATCH:{name}")
            target = workspace / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return manifest


def compute(archive_path: Path, publish_root: Path, ready: Path, runtime_root: Path) -> dict[str, Any]:
    runtime_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="source-lead-remote-", dir=runtime_root) as temporary:
        workspace = Path(temporary)
        request = extract_verified(archive_path, workspace)
        output = workspace / "result"
        output.mkdir()
        shutil.copy2(workspace / "inputs/source_lead_state.json", output / "state.json")
        command = [
            "/usr/bin/python3", "-B", str(workspace / "code/work/run_source_lead_shadow_v1.py"),
            "--divergence-state", str(workspace / "inputs/divergence_state.json"),
            "--card-journal", str(workspace / "inputs/cards.jsonl"),
            "--model-card-state", str(workspace / "inputs/model_card_state.json"),
            "--normal-state", str(workspace / "inputs/normal_state.json"),
            "--official-closeouts", str(workspace / "inputs/official_closeouts.json"),
            "--contract", str(workspace / "inputs/source_lead_contract.json"),
            "--lifecycle-contract", str(workspace / "inputs/lifecycle_contract.json"),
            "--state", str(output / "state.json"),
            "--receipt-journal", str(output / "receipts.jsonl"),
            "--lifecycle-journal", str(output / "lifecycle.jsonl"),
            "--report", str(output / "latest.json"),
            "--daily-report", str(output / "daily_latest.md"),
        ]
        completed = subprocess.run(
            command,
            cwd=workspace / "code",
            text=True,
            capture_output=True,
            timeout=300,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                f"SOURCE_LEAD_REMOTE_WORKER_FAILED:{completed.returncode}:"
                f"{(completed.stderr or completed.stdout)[-2000:]}"
            )
        state = json.loads((output / "state.json").read_text(encoding="utf-8"))
        report = json.loads((output / "latest.json").read_text(encoding="utf-8"))
        if (
            state.get("schema_version") != "source_lead_shadow_state_v1"
            or report.get("schema_version") != "source_lead_shadow_report_v1"
            or report.get("pnl_double_counted") != 0
        ):
            raise ValueError("SOURCE_LEAD_REMOTE_RESULT_CONTRACT_INVALID")
        generation = f"source-lead-{request['request_id'][:24]}"
        destination = publish_root / "generations" / generation
        destination.mkdir(parents=True, exist_ok=True)
        files = []
        for name in RESULT_FILES:
            source = output / name
            if not source.exists():
                source.write_text("", encoding="utf-8")
            target = destination / name
            shutil.copy2(source, target)
            files.append({
                "name": name,
                "path": f"source_lead_remote_canary_v1/generations/{generation}/{name}",
                "bytes": target.stat().st_size,
                "sha256": sha256_file(target),
            })
        result = {
            "schema_version": SCHEMA,
            "task": TASK,
            "status": "ready",
            "generation": generation,
            "request_id": request["request_id"],
            "completed_at_utc": utc_now(),
            "files": files,
            "safety": dict(SAFETY),
            "worker_stdout": completed.stdout[-1000:],
        }
        atomic_json(ready, result)
        return result


def verify_result(manifest_path: Path, result_root: Path, expected_archive: Path) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="source-lead-request-check-") as temporary:
        request = extract_verified(expected_archive, Path(temporary))
    if (
        manifest.get("schema_version") != SCHEMA
        or manifest.get("task") != TASK
        or manifest.get("status") != "ready"
        or manifest.get("safety") != SAFETY
        or manifest.get("request_id") != request.get("request_id")
    ):
        raise ValueError("REMOTE_RESULT_MANIFEST_INVALID")
    generation = str(manifest.get("generation") or "")
    if not generation.startswith("source-lead-") or "/" in generation:
        raise ValueError("REMOTE_RESULT_GENERATION_INVALID")
    seen = set()
    for row in manifest.get("files") or []:
        name = str(row.get("name") or "")
        expected = f"source_lead_remote_canary_v1/generations/{generation}/{name}"
        path = result_root / "generations" / generation / name
        if name not in RESULT_FILES or name in seen or row.get("path") != expected:
            raise ValueError(f"REMOTE_RESULT_FILE_INVALID:{name}")
        if (
            not path.is_file()
            or path.stat().st_size != int(row["bytes"])
            or sha256_file(path) != row.get("sha256")
        ):
            raise ValueError(f"REMOTE_RESULT_HASH_MISMATCH:{name}")
        seen.add(name)
    if seen != set(RESULT_FILES):
        raise ValueError("REMOTE_RESULT_FILE_SET_INCOMPLETE")
    receipt = {**manifest, "verified_at_utc": utc_now(), "canonical_publish": False}
    atomic_json(result_root / "verification_receipt.json", receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    request = sub.add_parser("request")
    request.add_argument("--repo", type=Path, required=True)
    request.add_argument("--archive", type=Path, required=True)
    for name in INPUT_NAMES:
        request.add_argument("--" + name.replace("_", "-").removesuffix(".json").removesuffix(".jsonl"), type=Path, required=True)
    worker = sub.add_parser("compute")
    worker.add_argument("--archive", type=Path, required=True)
    worker.add_argument("--publish-root", type=Path, required=True)
    worker.add_argument("--ready", type=Path, required=True)
    worker.add_argument("--runtime-root", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--result-root", type=Path, required=True)
    verify.add_argument("--expected-archive", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "request":
        values = vars(args)
        inputs = {}
        for name in INPUT_NAMES:
            key = name.replace(".jsonl", "").replace(".json", "")
            inputs[name] = values[key]
        result = build_request(args.repo, args.archive, inputs)
    elif args.command == "compute":
        result = compute(args.archive, args.publish_root, args.ready, args.runtime_root)
    else:
        result = verify_result(args.manifest, args.result_root, args.expected_archive)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
