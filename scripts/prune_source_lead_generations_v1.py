#!/usr/bin/env python3
"""Bound Source Lead remote generations without touching canonical outputs."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil


SCHEMA = "source_lead_generation_retention_v1"
PREFIX = "source-lead-"


def tree_receipt(root: Path) -> dict:
    digest = hashlib.sha256()
    files = 0
    size = 0
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        file_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        row_size = path.stat().st_size
        digest.update(f"{relative}\0{row_size}\0{file_digest}\n".encode())
        files += 1
        size += row_size
    return {
        "path": str(root),
        "files": files,
        "bytes": size,
        "tree_sha256": digest.hexdigest(),
    }


def build_plan(root: Path, ready: Path, keep: int) -> dict:
    if keep < 2:
        raise ValueError("RETENTION_KEEP_TOO_SMALL")
    manifest = json.loads(ready.read_text(encoding="utf-8"))
    current = str(manifest.get("generation") or "")
    if not current.startswith(PREFIX) or "/" in current:
        raise ValueError("SOURCE_LEAD_READY_GENERATION_INVALID")
    generations = sorted(
        (
            path
            for path in root.iterdir()
            if path.is_dir() and path.name.startswith(PREFIX) and "/" not in path.name
        ),
        key=lambda path: (path.stat().st_mtime_ns, path.name),
    )
    keep_names = {path.name for path in generations[-keep:]} | {current}
    if not (root / current).is_dir():
        raise ValueError("SOURCE_LEAD_READY_GENERATION_MISSING")
    delete = [tree_receipt(path) for path in generations if path.name not in keep_names]
    return {
        "schema_version": SCHEMA,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "root": str(root),
        "ready_generation": current,
        "keep_count": keep,
        "kept_generations": sorted(keep_names),
        "delete": delete,
        "delete_bytes": sum(row["bytes"] for row in delete),
        "safety": {
            "canonical_outputs_changed": False,
            "paper_state_changed": False,
            "live_orders": 0,
            "risk_changed": False,
            "telegram_changed": False,
        },
    }


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def apply_plan(plan: dict) -> None:
    root = Path(plan["root"]).resolve()
    for row in plan["delete"]:
        target = Path(row["path"]).resolve()
        if target.parent != root or not target.name.startswith(PREFIX):
            raise ValueError(f"RETENTION_TARGET_UNSAFE:{target}")
        if tree_receipt(target) != row:
            raise ValueError(f"RETENTION_TARGET_CHANGED:{target}")
    for row in plan["delete"]:
        shutil.rmtree(Path(row["path"]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ready", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=30)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    plan = build_plan(args.root.resolve(), args.ready.resolve(), args.keep)
    atomic_json(args.receipt, plan)
    if args.apply:
        apply_plan(plan)
        plan["applied_at_utc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        plan["status"] = "APPLIED"
        atomic_json(args.receipt, plan)
    else:
        plan["status"] = "DRY_RUN"
    print(json.dumps(plan, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
