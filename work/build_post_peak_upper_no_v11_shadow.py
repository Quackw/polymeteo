#!/usr/bin/env python3
"""Build the causal post-peak upper-NO v11 paper board."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

import core.post_peak_upper_no_v11 as v11_contract  # noqa: E402
from core.post_peak_upper_no_v11 import SCHEMA_VERSION, build_v11_case_observation  # noqa: E402


DEFAULT_INPUT = ROOT / "outputs" / "temperature_ladder_books" / "latest.json"
DEFAULT_TIMING = ROOT / "outputs" / "peak_timing_shadow_v2" / "state.json"
DEFAULT_OUTPUT = ROOT / "outputs" / "post_peak_upper_no_v11_shadow" / "latest.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def payload_sha256(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def version_manifest(source: dict[str, Any], timing: dict[str, Any], *, stake_usd: float, fee_rate: float) -> dict[str, Any]:
    manifest = {
        "schema_version": "post_peak_upper_no_v11_version_manifest_v1",
        "board_builder_code_sha256": file_sha256(Path(__file__).resolve()),
        "selection_contract_code_sha256": file_sha256(Path(v11_contract.__file__).resolve()),
        "source_evidence_builder_sha256": source.get("evidence_builder_sha256"),
        "source_capture_schema_version": source.get("schema_version"),
        "timing_schema_version": timing.get("schema_version"),
        "selection_formula": "weather_first_post_peak_next_bucket_no_then_book",
        "selection_formula_changed": True,
        "market_probability_used": False,
        "stake_usd": float(stake_usd),
        "fee_rate": float(fee_rate),
    }
    return {**manifest, "version_bundle_sha256": payload_sha256(manifest)}


def build_payload(source: dict[str, Any], timing: dict[str, Any], *, stake_usd: float, fee_rate: float) -> dict[str, Any]:
    rows = source.get("rows") if isinstance(source.get("rows"), list) else []
    timing_rows = timing.get("rows") if isinstance(timing.get("rows"), list) else []
    timing_index = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or "")): row
        for row in timing_rows if isinstance(row, dict)
    }
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = (
            str(row.get("capture_generation_id") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
        )
        grouped[key].append(row)
    cases = [
        build_v11_case_observation(
            case_rows,
            peak_timing=timing_index.get((key[1], key[2])),
            stake_usd=stake_usd,
            fee_rate=fee_rate,
        )
        for key, case_rows in sorted(grouped.items())
    ]
    manifest = version_manifest(source, timing, stake_usd=stake_usd, fee_rate=fee_rate)
    return {
        "schema_version": "post_peak_upper_no_v11_shadow_board_v1",
        "case_schema_version": SCHEMA_VERSION,
        "version_manifest": manifest,
        "version_bundle_sha256": manifest["version_bundle_sha256"],
        "generated_at_utc": utc_now(),
        "source_capture_generation_id": source.get("capture_generation_id"),
        "source_evidence_builder_sha256": source.get("evidence_builder_sha256"),
        "source_schema_version": source.get("schema_version"),
        "timing_generated_at_utc": timing.get("generated_at_utc"),
        "timing_schema_version": timing.get("schema_version"),
        "source_row_count": len(rows),
        "cases": cases,
        "summary": {
            "cases": len(cases),
            "paper_ready_cases": sum(case.get("paper_candidate_status") == "ready" for case in cases),
            "observation_only_cases": sum(case.get("paper_candidate_status") != "ready" for case in cases),
            "cases_with_one_monetary_selection": sum(case.get("single_monetary_paper_selection") is not None for case in cases),
            "atomic_complete_cases": sum(case.get("atomic_generation_status") == "complete" for case in cases),
            "observations_preserved": sum(int(case.get("observations_preserved") or 0) for case in cases),
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--timing", type=Path, default=DEFAULT_TIMING)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    try:
        source = json.loads(args.input.read_text(encoding="utf-8"))
        timing = json.loads(args.timing.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot read v11 source: {exc}") from exc
    payload = build_payload(source, timing, stake_usd=args.stake_usd, fee_rate=args.fee_rate)
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
