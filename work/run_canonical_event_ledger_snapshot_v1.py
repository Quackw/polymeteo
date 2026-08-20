#!/usr/bin/env python3
"""Run the frozen canonical ledger against stable read-only input snapshots."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_copy(source: Path, destination: Path, attempts: int = 3) -> str:
    """Copy one atomically-published source and prove it stayed stable while read."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(attempts):
        before = sha256(source)
        temporary = destination.with_name(f".{destination.name}.{os.getpid()}.{attempt}")
        shutil.copyfile(source, temporary)
        copied = sha256(temporary)
        after = sha256(source)
        if before == copied == after:
            os.replace(temporary, destination)
            return copied
        temporary.unlink(missing_ok=True)
    raise RuntimeError(f"source_changed_during_snapshot:{source}")


def main() -> int:
    from work import build_canonical_event_ledger_v1 as ledger

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=Path("/run/weather-canonical-event-ledger-v1"),
    )
    args = parser.parse_args()
    inputs = {
        "proposal": args.project_root / "outputs/single_owner_proposal_board_v2/latest.json",
        "owner": args.project_root / "outputs/single_owner_lifecycle_v2/state.json",
        "edge": args.project_root / "outputs/edge_receipt_v1/latest.json",
    }
    snapshots = {name: args.runtime_dir / f"{name}.json" for name in inputs}
    for name, source in inputs.items():
        stable_copy(source, snapshots[name])

    sys.argv = [
        "build_canonical_event_ledger_v1.py",
        "--proposal-board", str(snapshots["proposal"]),
        "--owner-state", str(snapshots["owner"]),
        "--edge", str(snapshots["edge"]),
    ]
    return ledger.main()


if __name__ == "__main__":
    raise SystemExit(main())
