#!/usr/bin/env python3
"""Create an atomic shadow probability passport from ladder latest.json."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.atomic_probability_passport import build_atomic_probability_passport  # noqa: E402
from forecast.normal_bucket_probabilities import (  # noqa: E402
    load_normal_error_calibration,
    load_run_matched_normal_error_calibration,
)
from project_paths import BASE_DIR  # noqa: E402


DEFAULT_INPUT = BASE_DIR / "outputs" / "temperature_ladder_books" / "latest.json"
DEFAULT_OUTPUT = BASE_DIR / "outputs" / "atomic_probability_passport" / "latest.json"
DEFAULT_ARCHIVE = BASE_DIR / "outputs" / "atomic_probability_passport" / "archive"


def builder_identity() -> dict[str, str]:
    files = [
        ROOT / "core" / "atomic_probability_passport.py",
        ROOT / "forecast" / "bucket_probability_surface.py",
        ROOT / "forecast" / "normal_bucket_probabilities.py",
        Path(__file__).resolve(),
    ]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return {
        "probability_builder_sha256": digest.hexdigest(),
        "probability_builder_file_count": str(len(files)),
    }


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_gzip_json(path: Path, payload: dict) -> None:
    """Write a deterministic, atomic gzip JSON archive generation."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(
                filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0
            ) as compressed:
                body = json.dumps(
                    payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8") + b"\n"
                compressed.write(body)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--max-age-minutes", type=float, default=20.0)
    args = parser.parse_args()
    source = json.loads(args.input.read_text(encoding="utf-8"))
    payload = build_atomic_probability_passport(
        source,
        calibration_loader=lambda station, local_date: load_normal_error_calibration(
            station, target_local_date=local_date
        ),
        run_matched_calibration_loader=(
            lambda station, local_date, station_timezone, provenance:
            load_run_matched_normal_error_calibration(
                station,
                target_local_date=local_date,
                station_timezone=station_timezone,
                forecast_run_provenance=provenance,
            )
        ),
        reference_utc=datetime.now(timezone.utc),
        max_snapshot_age_minutes=args.max_age_minutes,
    )
    payload["builder_identity"] = builder_identity()
    atomic_write(args.output, payload)
    generation = payload.get("capture_generation_id") or "missing_generation"
    archive_path = args.archive_dir / f"{generation}.json.gz"
    if not archive_path.exists():
        atomic_gzip_json(archive_path, payload)
    print(json.dumps({
        "snapshot_status": payload.get("snapshot_status"),
        "capture_generation_id": payload.get("capture_generation_id"),
        "event_count": payload.get("event_count"),
        "complete_events": sum(1 for event in payload.get("events") or [] if event.get("source_status") == "complete"),
        "source_missing_events": sum(1 for event in payload.get("events") or [] if event.get("source_status") != "complete"),
        "decision_influence": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
