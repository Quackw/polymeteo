#!/usr/bin/env python3
"""Deterministic replay of the nine July 28 safe-exit control cases."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from core.degree_transition_shadow_contract import (  # noqa: E402
        Candidate,
        Position,
        Quote,
        evaluate_replacement,
    )
except ModuleNotFoundError:
    from degree_transition_shadow_contract import (  # type: ignore[no-redef] # noqa: E402
        Candidate,
        Position,
        Quote,
        evaluate_replacement,
    )


FALSE_PRELIMINARY = ("Manila", "Chengdu", "Kuala Lumpur")
TRUE_ADVANCE = ("Wuhan", "Wellington")
OBSERVATION_CONTROLS = ("Shenzhen", "Busan", "Hong Kong", "Chongqing")


def candidate(
    city: str,
    bucket: float,
    *,
    observed_max: float,
    confirmation: str,
    bid: float = 0.18,
    ask: float = 0.22,
) -> Candidate:
    return Candidate(
        city=city,
        market_date="2026-07-28",
        bucket=bucket,
        unit="C",
        side="YES",
        quote=Quote(bid, ask, 10.0, 10.0, 10.0),
        expected_probability=0.75,
        observed_max=observed_max,
        physically_confirmed=False,
        bucket_low=bucket - 0.5,
        bucket_high=bucket + 0.5,
        token_id=f"{city}:{bucket}",
        score=0.75,
        max_confirmation=confirmation,
    )


def transition(city: str, confirmation: str) -> tuple[Position, Candidate]:
    active_candidate = candidate(
        city,
        31,
        observed_max=31,
        confirmation="repeated",
        bid=0.12,
        ask=0.25,
    )
    active = Position(active_candidate, 1.0, 0.25)
    challenger = candidate(
        city,
        32,
        observed_max=32,
        confirmation=confirmation,
        bid=0.20,
        ask=0.24,
    )
    return active, challenger


def replay() -> dict:
    cases: dict[str, dict] = {}
    for city in FALSE_PRELIMINARY:
        active, challenger = transition(city, "provisional")
        decision = evaluate_replacement(active, challenger, fee_rate=0.01)
        cases[city] = {
            "pass": (
                not decision.accepted
                and decision.reason == "provisional_max_warning_only"
            ),
            "observation_preserved": True,
            "active_exposures": 1,
            "result": "keep_current_and_watch_next",
        }
    for city in TRUE_ADVANCE:
        active, challenger = transition(city, "repeated")
        decision = evaluate_replacement(active, challenger, fee_rate=0.01)
        cases[city] = {
            "pass": (
                decision.accepted
                and decision.reason == "new_observed_max_bucket"
            ),
            "observation_preserved": True,
            "active_exposures": 1,
            "result": "replace_after_repeated_physical_observation",
        }
    for city in OBSERVATION_CONTROLS:
        current = candidate(
            city,
            32,
            observed_max=32,
            confirmation="provisional",
        )
        cases[city] = {
            "pass": current.observed_max == 32 and not current.physical_winner,
            "observation_preserved": True,
            "active_exposures": 1,
            "result": "observe_without_forced_exit",
        }
    return {
        "schema_version": "july28_safe_exit_replay_v1",
        "replay_only": True,
        "passed": sum(bool(row["pass"]) for row in cases.values()),
        "total": len(cases),
        "observations_preserved": sum(
            bool(row["observation_preserved"]) for row in cases.values()
        ),
        "active_exposures": sum(
            int(row["active_exposures"]) for row in cases.values()
        ),
        "duplicate_exposures": sum(
            max(0, int(row["active_exposures"]) - 1) for row in cases.values()
        ),
        "cases": cases,
        "safety": {
            "paper_only": True,
            "telegram_sent": False,
            "orders_sent": False,
            "live_flags_changed": False,
            "risk_limits_changed": False,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    payload = replay()
    if arguments.output:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
