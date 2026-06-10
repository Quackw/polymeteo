"""Small helper functions for polymeteo_source_upgrade_package.

Pure helper layer only: no package orchestration and no runtime side effects
except the explicit JSON file read in load_json_file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, Iterable, Sequence, Tuple


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def load_json_file(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def run_optional_analysis_block(
    block_name: str,
    builder: Callable[[], Dict[str, object]],
) -> Tuple[Dict[str, object], Dict[str, object]]:
    try:
        outputs = builder() or {}
        artifact_paths = [str(value) for value in outputs.values() if isinstance(value, Path)]
        return outputs, {
            "block_name": block_name,
            "status": "ok",
            "artifact_count": len(artifact_paths),
            "artifacts": ", ".join(Path(path).name for path in artifact_paths[:8]),
            "notes": "",
        }
    except Exception as exc:
        return {}, {
            "block_name": block_name,
            "status": "failed",
            "artifact_count": 0,
            "artifacts": "",
            "notes": f"{type(exc).__name__}: {exc}",
        }


def render_nightly_integration_changelog(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Nightly integration changelog",
        "",
        "This file records which canonical-analysis blocks are wired into the canonical nightly contour and whether they completed in the current run.",
        "",
        "| Block | Status | Artifacts | Notes |",
        "| --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {block_name} | {status} | {artifact_count} | {notes} |".format(
                block_name=row.get("block_name") or "",
                status=row.get("status") or "",
                artifact_count=row.get("artifact_count") or 0,
                notes=row.get("notes") or row.get("artifacts") or "",
            )
        )
    return "\n".join(lines) + "\n"
