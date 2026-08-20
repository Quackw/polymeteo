#!/usr/bin/env python3
"""Read-only replay of current canonical artifacts through Stage 2 contracts."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import canonical_core_contracts_v1 as core  # noqa: E402


def read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise core.CoreContractError(f"object expected: {path}")
    return value


def build(
    proposal_board: dict[str, Any], owner: dict[str, Any], edge: dict[str, Any],
    registry: dict[str, Any], registry_sha256: str, *, reference: datetime,
    stations: set[str] | None = None, limit: int | None = None,
) -> dict[str, Any]:
    bundles, errors = [], []
    cards = [row for row in proposal_board.get("cards") or [] if isinstance(row, dict)]
    if stations:
        cards = [row for row in cards if str(row.get("station") or "").upper() in stations]
    if limit is not None:
        cards = cards[:limit]
    for card in cards:
        try:
            bundles.append(core.adapt_bundle(card, owner, edge, registry))
        except Exception as error:
            errors.append({
                "market_event_id": core.market_event_id(card), "target_token": card.get("token_id"),
                "status": "CONTRACT_ERROR", "reason": f"{type(error).__name__}: {error}",
            })
    status = "PROVEN" if not errors and len(bundles) == len(cards) else "CONTRADICTED"
    return {
        "schema_version": "canonical_core_contract_replay_report_v1",
        "generated_at_utc": reference.isoformat(), "registry_sha256": registry_sha256,
        "mode": "READ_ONLY_ADAPTER_REPLAY", "status": status,
        "summary": {"cards_seen": len(cards), "bundles_valid": len(bundles), "contract_errors": len(errors)},
        "bundles": bundles, "errors": errors, "input_state_rewritten": False,
        "model_formula_recomputed": False, "bucket_reselected": False, "filter_added": False,
        "safety": dict(core.SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=ROOT / "config/canonical_core_contracts_v1.json")
    parser.add_argument("--proposal-board", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/latest.json")
    parser.add_argument("--owner-state", type=Path, default=ROOT / "outputs/single_owner_lifecycle_v2/state.json")
    parser.add_argument("--edge", type=Path, default=ROOT / "outputs/edge_receipt_v1/latest.json")
    parser.add_argument("--station", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(); registry, registry_sha = core.load_registry(args.registry)
    inputs = [args.proposal_board, args.owner_state, args.edge]
    before = {str(path): hashlib_sha256(path) for path in inputs}
    report = build(read(args.proposal_board), read(args.owner_state), read(args.edge), registry, registry_sha,
                   reference=datetime.now(timezone.utc), stations={value.upper() for value in args.station} or None,
                   limit=args.limit)
    after = {str(path): hashlib_sha256(path) for path in inputs}
    if before != after:
        raise core.CoreContractError("contract replay mutated canonical inputs")
    report["input_sha256"] = before
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(args.output)
    print(core.canonical({"status": report["status"], **report["summary"], **core.SAFETY}))
    return 0 if report["status"] == "PROVEN" else 1


def hashlib_sha256(path: Path) -> str:
    import hashlib
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
