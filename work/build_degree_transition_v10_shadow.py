#!/usr/bin/env python3
"""Build the observation-only v10 paper comparison from atomic ladder books."""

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

import core.degree_transition_v10_shadow as v10_contract  # noqa: E402
from core.degree_transition_v10_shadow import (  # noqa: E402
    SCHEMA_VERSION,
    build_v10_case_observation,
)


DEFAULT_INPUT = ROOT / "outputs" / "temperature_ladder_books" / "latest.json"
DEFAULT_OUTPUT = ROOT / "outputs" / "degree_transition_v10_shadow" / "latest.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def payload_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def version_manifest(
    source: dict[str, Any],
    *,
    stake_usd: float,
    fee_rate: float,
) -> dict[str, Any]:
    """Freeze the exact evidence and selection code without changing logic."""

    manifest = {
        "schema_version": "degree_transition_v10_version_manifest_v1",
        "board_builder_code_sha256": file_sha256(Path(__file__).resolve()),
        "selection_contract_code_sha256": file_sha256(
            Path(v10_contract.__file__).resolve()
        ),
        "source_evidence_builder_sha256": source.get(
            "evidence_builder_sha256"
        ),
        "source_capture_schema_version": source.get("schema_version"),
        "selection_formula": "best_executable_expected_pnl_after_entry_costs",
        "selection_formula_changed": False,
        "stake_usd": float(stake_usd),
        "fee_rate": float(fee_rate),
    }
    return {
        **manifest,
        "version_bundle_sha256": payload_sha256(manifest),
    }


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


def build_payload(
    source: dict[str, Any],
    *,
    stake_usd: float,
    fee_rate: float,
) -> dict[str, Any]:
    rows = source.get("rows") if isinstance(source, dict) else []
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        key = (
            str(row.get("capture_generation_id") or ""),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
        )
        grouped[key].append(row)
    cases = [
        build_v10_case_observation(
            case_rows,
            stake_usd=stake_usd,
            fee_rate=fee_rate,
        )
        for _, case_rows in sorted(grouped.items())
    ]
    frozen_version = version_manifest(
        source,
        stake_usd=stake_usd,
        fee_rate=fee_rate,
    )
    return {
        "schema_version": "degree_transition_v10_shadow_board_v1",
        "case_schema_version": SCHEMA_VERSION,
        "version_manifest": frozen_version,
        "version_bundle_sha256": frozen_version["version_bundle_sha256"],
        "generated_at_utc": utc_now(),
        "source_capture_generation_id": source.get("capture_generation_id"),
        "source_evidence_builder_sha256": source.get(
            "evidence_builder_sha256"
        ),
        "source_schema_version": source.get("schema_version"),
        "source_row_count": len(rows) if isinstance(rows, list) else 0,
        "cases": cases,
        "summary": {
            "cases": len(cases),
            "cases_with_one_monetary_selection": sum(
                case.get("single_monetary_paper_selection") is not None
                for case in cases
            ),
            "atomic_complete_cases": sum(
                case.get("atomic_generation_status") == "complete"
                for case in cases
            ),
            "observations_preserved": sum(
                int(case.get("observations_preserved") or 0) for case in cases
            ),
            "market_favorite_one_share_hypotheses": sum(
                (
                    (case.get("forward_hypotheses") or {})
                    .get("market_favorite_one_share", {})
                    .get("token_id")
                ) is not None
                for case in cases
            ),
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
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.0)
    args = parser.parse_args()
    try:
        source = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot read atomic ladder snapshot: {exc}") from exc
    payload = build_payload(
        source,
        stake_usd=args.stake_usd,
        fee_rate=args.fee_rate,
    )
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
