#!/usr/bin/env python3
"""Build a read-only Transition V2 Canary 1 / activation readiness report."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_canary_readiness_v2 import (
    build_activation_readiness,
    build_canary1_card,
)


def read_json(path: Path) -> dict[str, Any]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def atomic_write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--weather-decision", action="append", type=Path, default=[])
    parser.add_argument("--execution-contract", type=Path)
    parser.add_argument(
        "--value-policy", type=Path,
        default=ROOT / "config/transition_v2_value_policy_v1.json",
    )
    parser.add_argument("--observer", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, required=True)
    parser.add_argument(
        "--registry", type=Path,
        default=ROOT / "config/transition_trading_v2_shadow_model_registry_v1.json",
    )
    parser.add_argument(
        "--contract", type=Path,
        default=ROOT / "config/transition_trading_v2.json",
    )
    parser.add_argument("--canary2", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    registry = read_json(args.registry)
    value_policy = read_json(args.value_policy)
    cards = []
    if bool(args.bundle) != bool(args.receipt):
        raise ValueError("--bundle and --receipt must be supplied together")
    if args.bundle and args.receipt:
        card = build_canary1_card(
            read_json(args.bundle), read_json(args.receipt), registry,
            weather_decisions=[read_json(path) for path in args.weather_decision],
            execution_contract=(
                read_json(args.execution_contract) if args.execution_contract else None
            ),
            value_policy=value_policy,
        )
        cards.append(card)
        atomic_write(args.output_dir / "canary1_card.json", card)
    report = build_activation_readiness(
        read_json(args.observer), read_json(args.outcomes), registry,
        read_json(args.contract), cards,
        read_json(args.canary2) if args.canary2 else None,
        value_policy,
    )
    atomic_write(args.output_dir / "latest.json", report)
    print(json.dumps({
        "status": report["status"],
        "blocking_gates": report["blocking_gates"],
        "activation_allowed_by_this_report": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
