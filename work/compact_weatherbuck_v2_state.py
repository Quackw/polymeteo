#!/usr/bin/env python3
"""One-time, backup-first compaction for the WeatherBuck v2 paper state."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

WORK = Path(__file__).resolve().parent
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))

from build_weatherbuck_v2 import (
    archive_runtime_observations,
    atomic_json,
    compact_runtime_state,
)


def _counts(state: dict[str, Any]) -> dict[str, int]:
    cases = state.get("cases") if isinstance(state.get("cases"), dict) else {}
    dynamic = (
        state.get("dynamic_heating_cases")
        if isinstance(state.get("dynamic_heating_cases"), dict)
        else {}
    )
    observed = (
        state.get("observed_cases")
        if isinstance(state.get("observed_cases"), dict)
        else {}
    )
    all_cases = [*cases.values(), *dynamic.values()]
    return {
        "cases": len(cases),
        "dynamic_heating_cases": len(dynamic),
        "observed_cases": len(observed),
        "replacements": sum(
            len(((row.get("dynamic_rotation_lane") or {}).get("replacements") or []))
            for row in all_cases if isinstance(row, dict)
        ),
        "settled_cases": sum(
            str(row.get("status") or "").upper() == "SETTLED"
            for row in cases.values() if isinstance(row, dict)
        ),
    }


def compact_file(
    state_path: Path,
    *,
    apply: bool,
    backup_path: Path | None = None,
) -> dict[str, Any]:
    before_bytes = state_path.stat().st_size
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if not isinstance(state, dict):
        raise ValueError("WeatherBuck state must be a JSON object")
    before_counts = _counts(state)
    archived_observations: list[dict[str, Any]] = []
    removed = compact_runtime_state(
        state,
        archived_observations=archived_observations,
    )
    after_counts = _counts(state)
    if before_counts != after_counts:
        raise RuntimeError(
            f"critical paper evidence counts changed: {before_counts} != {after_counts}"
        )
    compact_bytes = len(
        json.dumps(
            state,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ) + 1
    result = {
        "status": "ready_to_apply" if not apply else "applied",
        "state_path": str(state_path),
        "before_bytes": before_bytes,
        "after_bytes": compact_bytes,
        "saved_bytes": before_bytes - compact_bytes,
        "critical_counts": before_counts,
        "compacted_runtime_rows": removed,
        "raw_source_observations_preserved": True,
        "entry_or_settlement_evidence_removed": False,
    }
    if not apply:
        return result
    target_backup = backup_path or state_path.with_suffix(
        state_path.suffix + ".before-memory-compaction"
    )
    if target_backup.exists():
        raise FileExistsError(f"backup already exists: {target_backup}")
    shutil.copy2(state_path, target_backup)
    archive_result = archive_runtime_observations(
        state_path.parent,
        archived_observations,
    )
    state.setdefault("runtime_compaction", {})["latest_archive_batch"] = archive_result
    atomic_json(state_path, state)
    result["backup_path"] = str(target_backup)
    result["observation_archive"] = archive_result
    result["written_bytes"] = state_path.stat().st_size
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(
        compact_file(args.state, apply=args.apply, backup_path=args.backup),
        ensure_ascii=False,
        sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
