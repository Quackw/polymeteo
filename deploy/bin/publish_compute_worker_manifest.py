#!/usr/bin/env python3
"""Publish a checksum manifest after a remote shadow-model task completes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TASK_FILES: dict[str, tuple[str, ...]] = {
    "free_forecast_aligned": ("outputs/free_forecast_aligned_v1/latest.json", "outputs/free_forecast_pair_v1/latest.json"),
    "free_forecast": ("outputs/free_forecast_shadow_v1/latest.json",),
    "ifs": (
        "outputs/models/ifs_tmax_shadow.jsonl",
        "outputs/models/ifs_tmax_shadow_history.jsonl",
        "outputs/models/ifs_shadow_status.json",
    ),
    "aifs": (
        "outputs/models/aifs_tmax_shadow.jsonl",
        "outputs/models/aifs_tmax_shadow_history.jsonl",
        "outputs/models/aifs_shadow_status.json",
    ),
    "hrrr": (
        "outputs/us_hrrr_shadow_snapshot.json",
        "outputs/us_hrrr_shadow_history.jsonl",
        "outputs/us_model_grid_index_cache.json",
    ),
    "nbm": (
        "outputs/us_nbm_shadow_snapshot.json",
        "outputs/us_nbm_shadow_history.jsonl",
        "outputs/us_model_grid_index_cache.json",
    ),
    "gefs": (
        "inputs/herbie/rolling_tmax_shadow.json",
        "inputs/herbie/rolling_bucket_probabilities.jsonl",
        "inputs/herbie/cycle_history.jsonl",
        "outputs/herbie_server_refresh_status.json",
        "outputs/herbie_rolling_tmax_shadow.csv",
        "outputs/herbie_rolling_tmax_shadow.md",
        "outputs/herbie_rolling_bucket_probabilities.json",
        "outputs/herbie_rolling_bucket_probabilities.csv",
        "outputs/herbie_rolling_bucket_probabilities.md",
    ),
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def validate_task(root: Path, task: str) -> None:
    if task in {"free_forecast", "free_forecast_aligned"}:
        snapshot = read_json(root / TASK_FILES[task][0])
        if (snapshot.get("status") != "ok" or snapshot.get("shadow_only") is not True
                or snapshot.get("decision_influence") is not False
                or snapshot.get("live_trading_allowed") is not False):
            raise ValueError("free forecast is not a successful isolated shadow")
        models = ["gfs", "icon", "icon_eu"] if task == "free_forecast" else ["ifs", "aifs", "gfs", "icon", "icon_eu"]
        if not snapshot.get("rows") or not all(m in snapshot.get("models", []) for m in models):
            raise ValueError("free forecast is missing required models/rows")
        if any(r.get("station") in {"ZSJN", "ZHCC"} for r in snapshot["rows"]):
            raise ValueError("paused station in free forecast")
        lead = snapshot.get("max_lead_hours", 0)
        expected = 3*(lead+1) if task == "free_forecast" else 5*(lead//6+1)
        if lead < 48 or lead > 72 or snapshot.get("field_count") != expected:
            raise ValueError("free forecast horizon is incomplete")
        if task == "free_forecast_aligned" and (lead % 6 or snapshot.get("sampling_hours") != 6
                or any(r.get("comparison_cohort") != "aligned_6h_v1" or r.get("cycle_utc") != snapshot.get("cycle_utc") for r in snapshot["rows"])):
            raise ValueError("aligned sampling or cycle contract mismatch")
        if task == "free_forecast_aligned":
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from core.free_forecast_pair_v1 import unpack, MAX_PAIR_BYTES
            with (root / "outputs/free_forecast_pair_v1/latest.json").open('rb') as handle:
                parts, _ = unpack(handle.read(MAX_PAIR_BYTES+1))
            if parts['aligned'] != (root / TASK_FILES[task][0]).read_bytes():
                raise ValueError("free forecast pair component mismatch")
    elif task in {"ifs", "aifs"}:
        status = read_json(root / f"outputs/models/{task}_shadow_status.json")
        if status.get("status") != "ok" or status.get("mode") != "shadow_only":
            raise ValueError(f"{task} status is not a successful shadow result")
        if status.get("live_trading_allowed") is not False:
            raise ValueError(f"{task} result does not explicitly forbid live trading")
    elif task in {"hrrr", "nbm"}:
        snapshot = read_json(root / f"outputs/us_{task}_shadow_snapshot.json")
        if snapshot.get("shadow_only") is not True or snapshot.get("decision_influence") is not False:
            raise ValueError(f"{task} snapshot is not isolated shadow evidence")
    elif task == "gefs":
        status = read_json(root / "outputs/herbie_server_refresh_status.json")
        if status.get("status") != "ok" or status.get("shadow_only") is not True:
            raise ValueError("GEFS status is not a successful shadow result")


def build_manifest(root: Path, task: str) -> dict[str, Any]:
    validate_task(root, task)
    files = []
    for relative in TASK_FILES[task]:
        path = root / relative
        if not path.is_file() or path.stat().st_size <= 0:
            raise FileNotFoundError(f"missing or empty worker output: {path}")
        files.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha256(path)})
    completed = now_utc()
    return {
        "schema_version": 1,
        "task": task,
        "status": "ready",
        "shadow_only": True,
        "live_trading_allowed": False,
        "host": os.uname().nodename,
        "completed_at_utc": completed,
        "generation": f"{task}-{completed.replace(':', '').replace('+00:00', 'Z')}",
        "files": files,
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASK_FILES), required=True)
    parser.add_argument("--root", type=Path, default=Path("/srv/weather-compute/app"))
    parser.add_argument("--ready-dir", type=Path, default=Path("/srv/weather-compute/ready"))
    args = parser.parse_args()
    manifest = build_manifest(args.root.resolve(), args.task)
    atomic_json(args.ready_dir / f"{args.task}.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
