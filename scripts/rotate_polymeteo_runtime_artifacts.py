#!/usr/bin/env python3
"""Rotate oversized Polymeteo runtime artifacts without breaking active writers.

The script is intentionally conservative: by default it only reports what would
rotate. With --apply it copy-compresses each oversized file into
archive/runtime_artifacts/ and truncates the original path in place so long
running processes can continue appending to the same inode.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ARCHIVE_DIR = BASE_DIR / "archive" / "runtime_artifacts"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "runtime_artifact_rotation.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "runtime_artifact_rotation.md"

DEFAULT_TARGETS = {
    "reports/analysis/preview_gate_history.csv": 200 * 1024 * 1024,
    "data/dry_run_feature_log.jsonl": 250 * 1024 * 1024,
    "data/thermal_core_bucket_flip_quote_snapshots.jsonl": 250 * 1024 * 1024,
    "data/thermal_core_upper_no_early_quote_snapshots.jsonl": 250 * 1024 * 1024,
    "data/thermal_core_yes_lp_quote_snapshots.jsonl": 250 * 1024 * 1024,
    "data/thermal_core_yes_lp_v2_quote_snapshots.jsonl": 250 * 1024 * 1024,
    "data/thermal_core_printed_bucket_early_quote_snapshots.jsonl": 250 * 1024 * 1024,
    "data/polymarket_quote_history/*.jsonl": 250 * 1024 * 1024,
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rel_path(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return str(path)


def read_header(path: Path) -> bytes:
    if path.suffix.lower() != ".csv":
        return b""
    with path.open("rb") as handle:
        return handle.readline()


def copy_to_gzip(source: Path, archive_gz: Path, *, max_bytes_to_copy: int) -> None:
    archive_gz.parent.mkdir(parents=True, exist_ok=True)
    remaining = max(0, max_bytes_to_copy)
    with source.open("rb") as src, gzip.open(archive_gz, "wb", compresslevel=6) as dst:
        while remaining > 0:
            chunk = src.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            dst.write(chunk)
            remaining -= len(chunk)


def truncate_in_place(path: Path, *, header: bytes = b"") -> None:
    with path.open("r+b") as handle:
        handle.truncate(0)
        if header:
            handle.write(header)
        handle.flush()


def rotate_file(path: Path, *, max_bytes: int, apply: bool, generated_at_utc: str) -> dict[str, Any]:
    exists = path.exists()
    size = path.stat().st_size if exists else 0
    should_rotate = exists and size > max_bytes
    row: dict[str, Any] = {
        "path": rel_path(path),
        "exists": exists,
        "size_bytes": size,
        "max_bytes": max_bytes,
        "should_rotate": should_rotate,
        "rotated": False,
        "archive_gz": None,
        "error": None,
    }
    if not should_rotate:
        return row
    safe_name = rel_path(path).replace("/", "__")
    archive_gz = ARCHIVE_DIR / f"{generated_at_utc.replace(':', '').replace('+00:00', 'Z')}__{safe_name}.gz"
    row["archive_gz"] = rel_path(archive_gz)
    if not apply:
        return row
    try:
        header = read_header(path)
        copy_to_gzip(path, archive_gz, max_bytes_to_copy=size)
        truncate_in_place(path, header=header)
        row["rotated"] = True
        row["post_size_bytes"] = path.stat().st_size
        row["archive_size_bytes"] = archive_gz.stat().st_size
    except Exception as exc:  # pragma: no cover - operational guard.
        row["error"] = f"{type(exc).__name__}: {exc}"
    return row


def expand_targets(targets: Mapping[str, int]) -> list[tuple[str, Path, int]]:
    expanded: list[tuple[str, Path, int]] = []
    for relative, max_bytes in targets.items():
        if any(char in relative for char in "*?["):
            matches = sorted(BASE_DIR.glob(relative))
            if not matches:
                expanded.append((relative, BASE_DIR / relative, max_bytes))
            else:
                expanded.extend((relative, path, max_bytes) for path in matches)
            continue
        expanded.append((relative, BASE_DIR / relative, max_bytes))
    return expanded


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Runtime Artifact Rotation",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: **{'apply' if payload.get('apply') else 'dry-run'}**",
        "",
        "## Summary",
        "",
        f"- Oversized files: **{summary.get('oversized_files')}**",
        f"- Rotated files: **{summary.get('rotated_files')}**",
        f"- Errors: **{summary.get('errors')}**",
        "",
        "| path | size MB | limit MB | action | archive |",
        "|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        action = "rotated" if row.get("rotated") else ("would_rotate" if row.get("should_rotate") else "keep")
        if row.get("error"):
            action = f"error: {row.get('error')}"
        lines.append(
            f"| `{row.get('path')}` | {round(int(row.get('size_bytes') or 0) / 1024 / 1024, 2)} | "
            f"{round(int(row.get('max_bytes') or 0) / 1024 / 1024, 2)} | {action} | "
            f"`{row.get('archive_gz') or ''}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_rotation(
    *,
    apply: bool = False,
    targets: Mapping[str, int] = DEFAULT_TARGETS,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    generated = now_utc()
    rows = []
    for pattern, path, max_bytes in expand_targets(targets):
        row = rotate_file(path, max_bytes=max_bytes, apply=apply, generated_at_utc=generated)
        if pattern != row.get("path"):
            row["target_pattern"] = pattern
        rows.append(row)
    payload = {
        "generated_at_utc": generated,
        "mode": "runtime_artifact_rotation",
        "apply": apply,
        "policy": {
            "method": "copy_gzip_then_truncate_in_place",
            "archive_dir": rel_path(ARCHIVE_DIR),
            "csv_header_preserved": True,
        },
        "summary": {
            "oversized_files": sum(1 for row in rows if row.get("should_rotate")),
            "rotated_files": sum(1 for row in rows if row.get("rotated")),
            "errors": sum(1 for row in rows if row.get("error")),
        },
        "rows": rows,
    }
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Rotate oversized files. Without this flag, report only.")
    args = parser.parse_args(argv)
    payload = run_rotation(apply=args.apply)
    summary = payload["summary"]
    print(
        "runtime_artifact_rotation "
        f"mode={'apply' if args.apply else 'dry-run'} "
        f"oversized={summary['oversized_files']} "
        f"rotated={summary['rotated_files']} "
        f"errors={summary['errors']} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
