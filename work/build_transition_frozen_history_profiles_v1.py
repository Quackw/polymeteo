#!/usr/bin/env python3
"""Freeze pre-boundary daily history profiles for Transition V2 inference."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_v2 import parse_time
from core.transition_historical_context_v2 import build_daily_profiles
from core.transition_shadow_observer_v1 import (
    PROFILES_SCHEMA, validate_frozen_profiles,
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_artifact(labelled: Path, registry: dict) -> dict:
    labelled_sha = sha256(labelled)
    expected_sha = registry["dataset_sources"]["labelled_sha256"]
    if labelled_sha != expected_sha:
        raise ValueError("FROZEN_HISTORY_LABELLED_SOURCE_HASH_MISMATCH")
    boundary = parse_time(registry["shadow_activation_boundary_utc"])
    rows = [json.loads(line) for line in labelled.open() if line.strip()]
    eligible = [
        row for row in rows
        if (known := parse_time(row.get("label_known_at_utc"))) is not None
        and boundary is not None and known < boundary
    ]
    profiles = build_daily_profiles(eligible)
    artifact = {
        "schema_version": PROFILES_SCHEMA,
        "frozen_at_utc": registry["shadow_activation_boundary_utc"],
        "dataset_sources": {
            "labelled_sha256": labelled_sha,
            "labelled_row_count": len(rows),
            "eligible_pre_boundary_row_count": len(eligible),
        },
        "daily_profile_count": len(profiles),
        "station_count": len({profile["station"] for profile in profiles}),
        "daily_profiles": profiles,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "economic_eligible": False,
        },
    }
    validate_frozen_profiles(artifact, registry)
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labelled", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    artifact = build_artifact(args.labelled, registry)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(artifact, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "schema_version": artifact["schema_version"],
        "frozen_at_utc": artifact["frozen_at_utc"],
        "daily_profile_count": artifact["daily_profile_count"],
        "station_count": artifact["station_count"],
        "eligible_pre_boundary_row_count": artifact["dataset_sources"][
            "eligible_pre_boundary_row_count"
        ],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
