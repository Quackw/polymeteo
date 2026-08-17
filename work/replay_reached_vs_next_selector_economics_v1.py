#!/usr/bin/env python3
"""After-cost replay for the frozen reached-vs-next calibration samples.

The prospective calibration state already freezes one causal prediction per
station/day.  This diagnostic joins each frozen sample only to the immutable
atomic book from the same generation, tests a fixed-$1 YES entry in the
reached bucket, and scores it against the official closeout already attached
to the sample.  It never changes prospective state or authorizes an entry.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
from pathlib import Path
import sys
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_pre_reached_next_degree_flip_shadow_v1 as execution
from work import build_reached_vs_next_calibration_shadow_v1 as calibration


SCHEMA = "reached_vs_next_selector_economics_replay_v1"
SAFETY = dict(calibration.SAFETY)
ENTRY_CONTRACT = {
    "entry": {
        "stake_usd": 1.0,
        "fee_rate": 0.05,
        "minimum_entry_price": 0.005,
        "maximum_entry_price": 0.95,
        "market_policy": "MARKET_TAKER_FIXED_1USD",
    }
}


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_atomic(path: Path) -> dict[str, Any]:
    try:
        if path.suffix == ".gz":
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                value = json.load(stream)
        else:
            value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_for_generation(archive_dir: Path, generation: str) -> dict[str, Any]:
    for candidate in (
        archive_dir / f"{generation}.json.gz",
        archive_dir / f"{generation}.json",
    ):
        value = read_atomic(candidate)
        if str(value.get("capture_generation_id") or "") == generation:
            return value
    return {}


def _events(atomic: Mapping[str, Any], station: str, local_date: str) -> list[Mapping[str, Any]]:
    return [
        row for row in atomic.get("events") or []
        if isinstance(row, Mapping)
        and str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
    ]


def _quote(event: Mapping[str, Any], interval: Mapping[str, Any]) -> tuple[Mapping[str, Any] | None, str]:
    matches = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == "YES"
        and execution.intervals_equal(row.get("bucket_interval_c") or {}, interval)
    ]
    if len(matches) != 1:
        return None, "reached_quote_missing_or_duplicate"
    return matches[0], "PROVEN"


def _policy(probability: float, quote: Mapping[str, Any], outcome: int) -> dict[str, Any]:
    policy = execution.market_entry(
        quote, probability, ENTRY_CONTRACT,
        observed_at=str(quote.get("captured_at_utc") or ""),
    )
    if policy.get("status") != "FILLED":
        return {**policy, "official_pnl_usd": None, "official_outcome": outcome}
    shares = number(policy.get("shares"))
    total = number(policy.get("entry_total_cost_usd"))
    pnl = shares * float(outcome) - total if shares is not None and total is not None else None
    return {**policy, "official_pnl_usd": pnl, "official_outcome": outcome}


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _replay_causal_exits(rows: list[dict[str, Any]], archive_dir: Path) -> None:
    """Attach later full-depth TP paths without changing entry selection."""
    targets = {"TP25": 0.25, "TP50": 0.50, "TP90": 0.90}
    wanted: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for row in rows:
        token = str(row.get("target_token_id") or "")
        for policy_name in ("base_policy", "calibrated_policy"):
            policy = row.get(policy_name)
            if not token or not isinstance(policy, dict) or policy.get("status") != "FILLED":
                continue
            policy["causal_exit_lanes"] = {
                name: {"status": "PENDING", "target_return": target}
                for name, target in targets.items()
            }
            policy["latest_causal_executable_mark"] = None
            wanted.setdefault(token, []).append((row, policy_name))
    if not wanted:
        return

    for path in sorted(archive_dir.glob("*.json*")):
        atomic = read_atomic(path)
        for event in atomic.get("events") or []:
            if not isinstance(event, Mapping):
                continue
            station = str(event.get("icao") or "").upper()
            local_date = str(event.get("local_date") or "")
            for quote in event.get("market_ladder") or []:
                if not isinstance(quote, Mapping) or str(quote.get("side") or "").upper() != "YES":
                    continue
                token = str(quote.get("token_id") or "")
                for row, policy_name in wanted.get(token, []):
                    if station != row["station"] or local_date != row["local_date"]:
                        continue
                    policy = row[policy_name]
                    entered = _time(policy.get("entered_at_utc"))
                    captured = _time(quote.get("captured_at_utc"))
                    resolved = _time(row.get("resolved_at_utc"))
                    shares = number(policy.get("shares"))
                    total = number(policy.get("entry_total_cost_usd"))
                    if None in (entered, captured, shares, total) or captured <= entered:
                        continue
                    if resolved is not None and captured > resolved:
                        continue
                    fill = execution.full_bid_fill(quote, shares, ENTRY_CONTRACT["entry"]["fee_rate"])
                    if fill is None:
                        continue
                    pnl = float(fill["net_proceeds_usd"]) - total
                    observed_return = pnl / total
                    mark = {
                        **fill,
                        "book_hash": quote.get("book_hash"),
                        "quote_captured_at_utc": captured.isoformat(),
                        "pnl_after_all_costs_usd": pnl,
                        "return_after_all_costs": observed_return,
                    }
                    previous = policy.get("latest_causal_executable_mark")
                    previous_at = _time(previous.get("quote_captured_at_utc")) if isinstance(previous, Mapping) else None
                    if previous_at is None or captured > previous_at:
                        policy["latest_causal_executable_mark"] = mark
                    for lane_name, lane in policy["causal_exit_lanes"].items():
                        if lane["status"] != "PENDING" or observed_return + 1e-9 < lane["target_return"]:
                            continue
                        lane.update({
                            "status": "CLOSED_CAUSAL_DEPTH_PROVEN",
                            "closed_at_utc": captured.isoformat(),
                            "realized_pnl_usd": pnl,
                            "return_after_all_costs": observed_return,
                            "exit_fill": mark,
                        })


def _tp_portfolio(rows: Iterable[Mapping[str, Any]], name: str, lane_name: str) -> dict[str, Any]:
    policies = [row.get(name) for row in rows]
    filled = [row for row in policies if isinstance(row, Mapping) and row.get("status") == "FILLED"]
    lanes = [
        (row.get("causal_exit_lanes") or {}).get(lane_name) or {}
        for row in filled
    ]
    closed = [row for row in lanes if row.get("status") == "CLOSED_CAUSAL_DEPTH_PROVEN"]
    pnls = [number(row.get("realized_pnl_usd")) or 0.0 for row in closed]
    largest = max(pnls, default=0.0)
    combined_pnls = []
    for policy, lane in zip(filled, lanes):
        if lane.get("status") == "CLOSED_CAUSAL_DEPTH_PROVEN":
            combined_pnls.append(number(lane.get("realized_pnl_usd")) or 0.0)
        else:
            combined_pnls.append(number(policy.get("official_pnl_usd")) or 0.0)
    combined_largest = max(combined_pnls, default=0.0)
    return {
        "entries": len(filled),
        "closed": len(closed),
        "pending": len(filled) - len(closed),
        "realized_paper_tp_pnl_usd": sum(pnls),
        "largest_positive_case_usd": max(0.0, largest),
        "pnl_without_largest_positive_case_usd": sum(pnls) - max(0.0, largest),
        "tp_or_official_fallback_closed": len(combined_pnls),
        "tp_or_official_fallback_pnl_usd": sum(combined_pnls),
        "tp_or_official_fallback_largest_positive_case_usd": max(0.0, combined_largest),
        "tp_or_official_fallback_pnl_without_largest_positive_case_usd": (
            sum(combined_pnls) - max(0.0, combined_largest)
        ),
    }


def _portfolio(rows: Iterable[Mapping[str, Any]], name: str) -> dict[str, Any]:
    policies = [row.get(name) for row in rows]
    filled = [row for row in policies if isinstance(row, Mapping) and row.get("status") == "FILLED"]
    pnls = [number(row.get("official_pnl_usd")) for row in filled]
    scored = [value for value in pnls if value is not None]
    capital = sum(number(row.get("entry_total_cost_usd")) or 0.0 for row in filled)
    largest = max(scored, default=0.0)
    return {
        "causal_executable_entries": len(filled),
        "official_scored_entries": len(scored),
        "wins": sum(value > 0 for value in scored),
        "losses": sum(value < 0 for value in scored),
        "invested_capital_usd": capital,
        "official_pnl_usd": sum(scored),
        "largest_positive_case_usd": largest,
        "official_pnl_without_largest_positive_case_usd": sum(scored) - largest,
    }


def replay(state: Mapping[str, Any], archive_dir: Path) -> dict[str, Any]:
    calibration.validate_state(state)
    rows: list[dict[str, Any]] = []
    exclusions: dict[str, int] = {}

    def reject(reason: str) -> None:
        exclusions[reason] = exclusions.get(reason, 0) + 1

    for original in (state.get("samples") or {}).values():
        if not isinstance(original, Mapping) or original.get("status") != "RESOLVED":
            continue
        sample = dict(original)
        generation = str(sample.get("capture_generation_id") or "")
        station = str(sample.get("station") or "").upper()
        local_date = str(sample.get("local_date") or "")
        atomic = atomic_for_generation(archive_dir, generation)
        if not atomic:
            reject("immutable_atomic_generation_missing")
            continue
        events = _events(atomic, station, local_date)
        if len(events) != 1:
            reject("atomic_event_missing_or_duplicate")
            continue
        interval = ((sample.get("reached_bucket") or {}).get("bucket_interval_c") or {})
        quote, reason = _quote(events[0], interval)
        if quote is None:
            reject(reason)
            continue
        if str(quote.get("capture_generation_id") or "") != generation:
            reject("reached_quote_generation_mismatch")
            continue
        outcome = int(sample.get("outcome_reached_final") or 0)
        base_probability = number(sample.get("base_probability_reached_final"))
        calibrated_probability = number(sample.get("calibrated_probability_reached_final"))
        if base_probability is None or calibrated_probability is None:
            reject("frozen_probability_missing")
            continue
        rows.append({
            "station_day_id": sample.get("station_day_id"),
            "station": station,
            "local_date": local_date,
            "sample_id": sample.get("sample_id"),
            "capture_generation_id": generation,
            "observed_at_utc": sample.get("observed_at_utc"),
            "official_daily_max_c": sample.get("official_daily_max_c"),
            "resolved_at_utc": sample.get("resolved_at_utc"),
            "outcome_reached_final": outcome,
            "reached_bucket": sample.get("reached_bucket"),
            "target_token_id": quote.get("token_id"),
            "quote_book_hash": quote.get("book_hash"),
            "quote_captured_at_utc": quote.get("captured_at_utc"),
            "base_policy": _policy(base_probability, quote, outcome),
            "calibrated_policy": _policy(calibrated_probability, quote, outcome),
            "decision_influence": False,
        })
    _replay_causal_exits(rows, archive_dir)
    base_summary = _portfolio(rows, "base_policy")
    calibrated_summary = _portfolio(rows, "calibrated_policy")
    return {
        "schema_version": SCHEMA,
        "source_activation_boundary_utc": state.get("activation_boundary_utc"),
        "resolved_frozen_samples": sum(
            isinstance(row, Mapping) and row.get("status") == "RESOLVED"
            for row in (state.get("samples") or {}).values()
        ),
        "causal_rows": rows,
        "exclusion_counts": dict(sorted(exclusions.items())),
        "portfolio": {
            "base_probability_reached_yes": {
                "HOLD_OFFICIAL": base_summary,
                **{lane: _tp_portfolio(rows, "base_policy", lane) for lane in ("TP25", "TP50", "TP90")},
            },
            "calibrated_probability_reached_yes": {
                "HOLD_OFFICIAL": calibrated_summary,
                **{lane: _tp_portfolio(rows, "calibrated_policy", lane) for lane in ("TP25", "TP50", "TP90")},
            },
        },
        "contract": {
            "diagnostic_only": True,
            "prospective_state_influence": False,
            "paper_entry_influence": False,
            "same_generation_immutable_atomic_book_required": True,
            "fixed_one_dollar_market_execution": True,
            "fees_and_minimum_order_required": True,
            "official_settlement_only": True,
            "next_or_hotter_probability_never_treated_as_exact_next_probability": True,
            "official_hold_and_tp_lanes_are_alternative_not_additive": True,
            "tp_uses_only_later_pre_resolution_full_position_bid_depth": True,
        },
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibration-state", type=Path, required=True)
    parser.add_argument("--atomic-archive-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    state = calibration.read_json(args.calibration_state)
    board = replay(state, args.atomic_archive_dir)
    calibration.atomic_json(args.output, board)
    print(calibration.canonical({
        "resolved_frozen_samples": board["resolved_frozen_samples"],
        "causal_rows": len(board["causal_rows"]),
        "exclusion_counts": board["exclusion_counts"],
        "portfolio": board["portfolio"],
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
