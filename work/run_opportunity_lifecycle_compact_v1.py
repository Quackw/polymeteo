#!/usr/bin/env python3
"""Run the frozen opportunity lifecycle builder with bounded input projections."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.json_top_level_projection import read_top_level_projection
from work import build_opportunity_lifecycle_v1 as lifecycle
REQUIRED_STATE_FIELDS = (
    "activation_boundary_utc",
    "active_positions",
    "closed_positions",
    "last_generation_diagnostics",
    "opportunities",
    "safety",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--contract",
        type=Path,
        default=ROOT / "config/opportunity_lifecycle_v1.json",
    )
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "outputs/opportunity_lifecycle_v1/latest.json",
    )
    args = parser.parse_args()
    contract, contract_sha = lifecycle.load_contract(args.contract)
    states = {}
    for source in contract["sources"]:
        path = args.project_root / source["path"]
        if not path.exists() and source.get("optional") is True:
            continue
        state = read_top_level_projection(path, REQUIRED_STATE_FIELDS)
        states[str(source["strategy_id"])] = (state, lifecycle.file_sha256(path))
    report = lifecycle.build(
        contract,
        states,
        reference=datetime.now(timezone.utc),
    )
    report["contract_sha256"] = contract_sha
    report["input_projection"] = {
        "schema_version": "opportunity_lifecycle_input_projection_v1",
        "omitted_fields_do_not_influence_report": True,
        "decision_influence": False,
    }
    lifecycle.atomic_json(args.output, report)
    print(lifecycle.canonical({
        "lifecycle_cards": report["summary"]["lifecycle_cards"],
        "unique_economic_risks": report["summary"]["unique_economic_risks"],
        **lifecycle.SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
