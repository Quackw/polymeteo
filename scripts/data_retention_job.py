#!/usr/bin/env python3
from __future__ import annotations

"""
Conservative retention job for bulky local-only external data.

The job targets `external/` and is intentionally safe by default:
it runs in dry-run mode unless `--delete` is passed or the caller opts in.
"""

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


DEFAULT_RETENTION_DAYS = 7
DEFAULT_TARGET_DIR = BASE_DIR / "external"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "data_retention_external_latest.json"

RAW_WEATHER_EXTENSIONS = {
    ".grib",
    ".grib2",
    ".grb",
    ".grb2",
    ".idx",
    ".bufr",
    ".nc",
}
API_RESPONSE_EXTENSIONS = {".json", ".jsonl", ".log", ".txt"}
SKIP_DIR_NAMES = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}
DATA_HINTS = {
    "api",
    "cache",
    "download",
    "dwd",
    "ecmwf",
    "forecast",
    "gefs",
    "geomet",
    "grib",
    "meteo",
    "meteoblue",
    "metoffice",
    "noaa",
    "nomads",
    "openmeteo",
    "raw",
    "response",
    "weather",
}


@dataclass(frozen=True)
class RetentionCandidate:
    path: str
    bytes: int
    age_days: float
    reason: str


def _safe_relative(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def _retention_root_for_target(target_dir: Path) -> Path:
    resolved_target = Path(target_dir).resolve()
    if resolved_target.name != "external":
        raise ValueError("data retention target must be an external/ directory")
    base = BASE_DIR.resolve()
    return base if resolved_target.is_relative_to(base) else resolved_target.parent


def _has_data_hint(path: Path) -> bool:
    parts = [part.lower() for part in path.parts]
    stem = path.stem.lower()
    return any(hint in stem or hint in parts for hint in DATA_HINTS)


def _iter_external_files(target_dir: Path, skip_dir_names: Set[str]) -> Iterable[Path]:
    if not target_dir.exists():
        return []

    def walk() -> Iterable[Path]:
        for root, dirs, files in os.walk(target_dir):
            dirs[:] = [name for name in dirs if name not in skip_dir_names]
            root_path = Path(root)
            for filename in files:
                yield root_path / filename

    return walk()


def classify_candidate(path: Path, *, min_api_bytes: int = 1024 * 1024) -> Optional[str]:
    suffix = path.suffix.lower()
    if suffix in RAW_WEATHER_EXTENSIONS:
        return f"raw_weather_file:{suffix}"
    if suffix in API_RESPONSE_EXTENSIONS and path.stat().st_size >= min_api_bytes and _has_data_hint(path):
        return f"bulky_api_or_log:{suffix}"
    return None


def find_retention_candidates(
    *,
    target_dir: Path = DEFAULT_TARGET_DIR,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: Optional[float] = None,
    min_api_bytes: int = 1024 * 1024,
    skip_dir_names: Optional[Set[str]] = None,
) -> List[RetentionCandidate]:
    target_dir = Path(target_dir)
    now = time.time() if now is None else now
    cutoff_seconds = max(0, retention_days) * 24 * 60 * 60
    root = _retention_root_for_target(target_dir)
    candidates: List[RetentionCandidate] = []

    for path in _iter_external_files(target_dir, skip_dir_names or set(SKIP_DIR_NAMES)):
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                continue
            stat = path.stat()
            age_seconds = now - stat.st_mtime
            if age_seconds < cutoff_seconds:
                continue
            reason = classify_candidate(path, min_api_bytes=min_api_bytes)
            if reason is None:
                continue
            candidates.append(
                RetentionCandidate(
                    path=_safe_relative(path, root),
                    bytes=stat.st_size,
                    age_days=round(age_seconds / (24 * 60 * 60), 2),
                    reason=reason,
                )
            )
        except OSError:
            continue

    candidates.sort(key=lambda item: (item.reason, item.path))
    return candidates


def run_data_retention_job(
    *,
    target_dir: Path = DEFAULT_TARGET_DIR,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    dry_run: bool = True,
    report_path: Path = DEFAULT_REPORT_PATH,
    min_api_bytes: int = 1024 * 1024,
) -> Dict[str, object]:
    candidates = find_retention_candidates(
        target_dir=target_dir,
        retention_days=retention_days,
        min_api_bytes=min_api_bytes,
    )
    deleted: List[str] = []
    errors: List[Dict[str, str]] = []
    root = _retention_root_for_target(target_dir)

    if not dry_run:
        for candidate in candidates:
            path = root / candidate.path
            try:
                resolved = path.resolve()
                if not resolved.is_relative_to(Path(target_dir).resolve()):
                    errors.append({"path": candidate.path, "error": "candidate_outside_target"})
                    continue
                path.unlink()
                deleted.append(candidate.path)
            except OSError as exc:
                errors.append({"path": candidate.path, "error": str(exc)})

    result: Dict[str, object] = {
        "target_dir": str(Path(target_dir)),
        "retention_days": retention_days,
        "dry_run": dry_run,
        "candidates": [asdict(candidate) for candidate in candidates],
        "candidate_count": len(candidates),
        "candidate_bytes": sum(candidate.bytes for candidate in candidates),
        "deleted_count": len(deleted),
        "deleted_bytes": sum(candidate.bytes for candidate in candidates if candidate.path in set(deleted)),
        "deleted": deleted,
        "errors": errors,
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safely clean old bulky files under external/.")
    parser.add_argument("--days", type=int, default=DEFAULT_RETENTION_DAYS)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--min-api-bytes", type=int, default=1024 * 1024)
    parser.add_argument("--delete", action="store_true", help="Actually delete candidates. Default is dry-run.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    result = run_data_retention_job(
        target_dir=args.target,
        retention_days=args.days,
        dry_run=not args.delete,
        report_path=args.report,
        min_api_bytes=args.min_api_bytes,
    )
    mode = "dry-run" if result["dry_run"] else "delete"
    print(
        "data_retention_job "
        f"mode={mode} candidates={result['candidate_count']} "
        f"deleted={result['deleted_count']} bytes={result['candidate_bytes']}"
    )
    print(f"report={args.report}")
    return 0 if not result["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
