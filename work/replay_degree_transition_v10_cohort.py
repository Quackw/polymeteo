#!/usr/bin/env python3
"""Diagnostic R3 replay of the old degree-transition paper cohort.

Old entry passports predate the source-aligned v10 contract.  This replay can
therefore test soft probability selection and realized comparison PnL, but it
must never claim to prove the WU/HKO source repair causally.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.degree_transition_v10_shadow import execution_observation  # noqa: E402
from core.degree_transition_shadow_contract import taker_fee  # noqa: E402


ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _passports(position: dict[str, Any]) -> list[dict[str, Any]]:
    if position.get("position_type") == "transition_pair":
        return [
            leg.get("entry_passport")
            for leg in (position.get("legs") or {}).values()
            if isinstance(leg, dict) and isinstance(leg.get("entry_passport"), dict)
        ]
    passport = position.get("entry_passport")
    return [passport] if isinstance(passport, dict) else []


def _comparison_snapshot(position: dict[str, Any]) -> dict[str, Any]:
    for passport in _passports(position):
        comparison = passport.get("comparison_ladder_snapshot")
        if isinstance(comparison, dict):
            return comparison
    return {}


def _source_contract_status(position: dict[str, Any]) -> str:
    contracts = []
    for passport in _passports(position):
        weather = passport.get("weather_snapshot") or {}
        contract = weather.get("market_source_contract_v10")
        if isinstance(contract, dict):
            contracts.append(contract)
    return "source_aligned_v10_available" if contracts else "pre_repair_source_contract_unavailable"


def _legacy_state(candidate: dict[str, Any]) -> str:
    observed = _number(candidate.get("observed_max"))
    low = _number(candidate.get("bucket_low"))
    high = _number(candidate.get("bucket_high"))
    if observed is None:
        return "source_missing"
    if low is not None and observed < low:
        return "below_bucket"
    if high is not None and observed >= high:
        return "passed_above"
    return "inside_bucket"


def _diagnostic_row(
    role: str,
    candidate: dict[str, Any],
    track: dict[str, Any],
) -> dict[str, Any]:
    ask = _number(candidate.get("latest_ask"))
    bid = _number(candidate.get("latest_bid"))
    probability = _number(candidate.get("probability_yes", candidate.get("expected_probability")))
    executable = track.get("entry_execution_status") == "executable"
    return {
        "fetch_status": "ok",
        "side": candidate.get("side"),
        "token_id": candidate.get("token_id"),
        "bucket_c": candidate.get("bucket"),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": candidate.get("latest_bid_depth_usd"),
        "ask_depth_usd": candidate.get("latest_ask_depth_usd"),
        "spread": ask - bid if ask is not None and bid is not None else None,
        "fill_1usd": {
            "fully_filled": executable,
            "avg_price": track.get("entry_price") if executable else None,
            "cost_usd": 1.0 if executable else 0.0,
        },
        "model_features": {
            "exact_bucket_probability": {"probability": probability}
        },
        "weather_facts": {
            "market_source_contract_v10": {
                "decision_influence": False,
                "source_status": "legacy_reference_replay_only",
                "physical_bucket_state": {"state": _legacy_state(candidate)},
            }
        },
        "comparison_role": role,
    }


def replay(
    state: dict[str, Any],
    *,
    fee_rate: float = 0.05,
    probability_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    for key, position in (state.get("closed") or {}).items():
        if not isinstance(position, dict):
            continue
        if position.get("official_result_confirmed") is not True or position.get("local_day_finished") is not True:
            continue
        comparison = _comparison_snapshot(position)
        tracks = position.get("comparison_tracks") or {}
        results = position.get("comparison_results") or {}
        alternatives: dict[str, Any] = {}
        for role in ROLES:
            candidate = comparison.get(role)
            track = tracks.get(role)
            result = results.get(role)
            if not all(isinstance(value, dict) for value in (candidate, track, result)):
                alternatives[role] = {"status": "missing_evidence"}
                continue
            observation = execution_observation(
                _diagnostic_row(role, candidate, track),
                fee_rate=fee_rate,
                probability_weights=probability_weights,
            )
            alternatives[role] = {
                "status": result.get("status"),
                "execution": observation,
                "realized_hold_pnl_usd": (
                    (result.get("pnl") or {}).get("hold")
                    if result.get("status") == "officially_settled"
                    else None
                ),
            }
        selectable = [
            (role, value)
            for role, value in alternatives.items()
            if value.get("status") == "officially_settled"
            and (value.get("execution") or {}).get("entry_execution_status") == "executable"
            and (value.get("execution") or {}).get("expected_pnl_after_entry_costs_usd") is not None
        ]
        selected = max(
            selectable,
            key=lambda item: float(item[1]["execution"]["expected_pnl_after_entry_costs_usd"]),
            default=None,
        )
        selected_role = selected[0] if selected else None
        realized = (
            _number(selected[1].get("realized_hold_pnl_usd"))
            if selected else None
        )
        market_favorite = max(
            (
                (role, value, _number((tracks.get(role) or {}).get("entry_price")))
                for role, value in alternatives.items()
                if value.get("status") == "officially_settled"
                and (tracks.get(role) or {}).get("entry_execution_status") == "executable"
                and _number((tracks.get(role) or {}).get("entry_price")) is not None
            ),
            key=lambda item: float(item[2]),
            default=None,
        )
        one_share_pnl = None
        one_share_stake = None
        one_share_role = None
        if market_favorite is not None:
            one_share_role, favorite_value, one_share_stake = market_favorite
            result = results.get(one_share_role) or {}
            final_value = _number(result.get("final_value_per_share"))
            if final_value is not None and one_share_stake is not None:
                one_share_pnl = (
                    final_value
                    - one_share_stake
                    - taker_fee(1.0, one_share_stake, fee_rate)
                )
        cases.append({
            "case_key": str(key),
            "city": position.get("city"),
            "market_date": position.get("market_date"),
            "source_contract_status": _source_contract_status(position),
            "replay_scope": "R3_soft_selection_on_legacy_weather_reference",
            "causal_source_repair_proven": False,
            "alternatives": alternatives,
            "selected_role": selected_role,
            "realized_hold_pnl_usd": realized,
            "current_no_hold_pnl_usd": _number(
                alternatives.get("current_no", {}).get("realized_hold_pnl_usd")
            ),
            "v9_selected_hold_pnl_usd": _number((position.get("pnl") or {}).get("hold")),
            "market_favorite_one_share": {
                "comparison_role": one_share_role,
                "stake_usd": one_share_stake,
                "shares": 1.0 if one_share_role is not None else None,
                "realized_hold_pnl_usd": (
                    round(one_share_pnl, 6) if one_share_pnl is not None else None
                ),
                "hard_price_filter": False,
                "all_cases_keep_nonzero_position": one_share_stake is not None and one_share_stake > 0.0,
            },
        })
    replay_values = [case["realized_hold_pnl_usd"] for case in cases if case["realized_hold_pnl_usd"] is not None]
    current_no_values = [case["current_no_hold_pnl_usd"] for case in cases if case["current_no_hold_pnl_usd"] is not None]
    v9_values = [case["v9_selected_hold_pnl_usd"] for case in cases if case["v9_selected_hold_pnl_usd"] is not None]
    one_share_values = [
        case["market_favorite_one_share"]["realized_hold_pnl_usd"]
        for case in cases
        if case["market_favorite_one_share"]["realized_hold_pnl_usd"] is not None
    ]
    one_share_stakes = [
        case["market_favorite_one_share"]["stake_usd"]
        for case in cases
        if case["market_favorite_one_share"]["stake_usd"] is not None
    ]
    without_largest = list(replay_values)
    if without_largest and max(without_largest) > 0:
        without_largest.remove(max(without_largest))
    one_share_without_largest = list(one_share_values)
    if one_share_without_largest and max(one_share_without_largest) > 0:
        one_share_without_largest.remove(max(one_share_without_largest))
    return {
        "schema_version": "degree_transition_v10_diagnostic_replay_v1",
        "cases": cases,
        "summary": {
            "official_cases": len(cases),
            "source_aligned_v10_cases": sum(case["source_contract_status"] == "source_aligned_v10_available" for case in cases),
            "pre_repair_diagnostic_cases": sum(case["source_contract_status"] != "source_aligned_v10_available" for case in cases),
            "r3_cases_with_realized_comparison": len(replay_values),
            "r3_soft_selection_hold_pnl_usd": round(sum(replay_values), 6),
            "r3_pnl_without_largest_winner_usd": round(sum(without_largest), 6),
            "current_no_available_cases": len(current_no_values),
            "current_no_hold_pnl_usd": round(sum(current_no_values), 6),
            "v9_available_cases": len(v9_values),
            "v9_selected_hold_pnl_usd": round(sum(v9_values), 6),
            "market_favorite_one_share_cases": len(one_share_values),
            "market_favorite_one_share_total_stake_usd": round(sum(one_share_stakes), 6),
            "market_favorite_one_share_hold_pnl_usd": round(sum(one_share_values), 6),
            "market_favorite_one_share_pnl_without_largest_winner_usd": round(
                sum(one_share_without_largest), 6
            ),
            "market_favorite_one_share_wins": sum(value > 0.0 for value in one_share_values),
            "market_favorite_one_share_losses": sum(value <= 0.0 for value in one_share_values),
        },
        "limitations": [
            "old passports do not contain market_source_contract_v10",
            "R3 uses the legacy weather reference and cannot prove the WU/HKO source repair",
            "only officially settled and entry-executable comparison roles can be scored",
            "market-favorite one-share sizing is an in-sample diagnostic hypothesis, not a promoted rule",
        ],
        "probability_weights": probability_weights,
        "decision_influence": False,
    }


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    state = json.loads(args.state.read_text(encoding="utf-8"))
    payload = replay(state, fee_rate=args.fee_rate)
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
