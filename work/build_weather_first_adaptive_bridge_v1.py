#!/usr/bin/env python3
"""Forward-only weather-first basket selection with bounded adaptive paper sizing."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as execution
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine

CONTRACT_SCHEMA = "weather_first_adaptive_bridge_contract_v1"
STATE_SCHEMA = "weather_first_adaptive_bridge_state_v1"
REPORT_SCHEMA = "weather_first_adaptive_bridge_report_v1"
COHORT_ID = "weather_first_adaptive_bridge_v1"
SAFETY = dict(engine.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("weather-first bridge contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("weather-first bridge safety mismatch")
    selection = value.get("selection") or {}
    if selection.get("forbidden_roles") != ["current_no", "higher_step_2_yes"]:
        raise ValueError("weather-first forbidden-role contract mismatch")
    execution_cfg = value.get("execution") or {}
    base = engine.number(execution_cfg.get("base_cash_usd"))
    cap = engine.number(execution_cfg.get("maximum_total_cost_usd"))
    ceiling = engine.number(execution_cfg.get("maximum_entry_average_ask_for_tp25_feasibility"))
    if base != 1.0 or cap is None or not 1.0 < cap <= 5.25 or ceiling != 0.8:
        raise ValueError("weather-first capital or TP feasibility bound invalid")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("weather-first automatic promotion forbidden")
    return value, engine.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def initialize_state(contract_sha256: str, jump_state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    baseline = sorted(str(key) for key in (jump_state.get("observations_by_id") or {}))
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_observation_ids": baseline,
        "processed_observation_ids": baseline,
        "opportunities": {},
        "last_diagnostics": {"status": "INITIALIZED_FORWARD_ONLY", "baseline_observations": len(baseline)},
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def load_jump_journal_rows(
    journal_dir: Path,
    *,
    boundary: datetime,
    processed_ids: set[str],
) -> dict[str, dict[str, Any]]:
    """Load only post-boundary, still-unprocessed receipts from daily JSONL journals."""
    result: dict[str, dict[str, Any]] = {}
    boundary_day = boundary.date().isoformat()
    for path in sorted(journal_dir.glob("observations_*.jsonl")):
        journal_day = path.stem.removeprefix("observations_")
        if journal_day < boundary_day:
            continue
        with path.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                observation_id = str(row.get("observation_id") or "")
                observed = engine.parse_time(row.get("trigger_observed_at_utc"))
                if not observation_id or observation_id in processed_ids or observed is None or observed <= boundary:
                    continue
                result[observation_id] = row
    return result


def load_all_jump_journal_ids(journal_dir: Path) -> set[str]:
    """Build a compact initialization baseline from append-only receipt journals."""
    result: set[str] = set()
    for path in sorted(journal_dir.glob("observations_*.jsonl")):
        with path.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get("observation_id"):
                    result.add(str(row["observation_id"]))
    return result


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("weather-first bridge state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("weather-first frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("weather-first state integrity mismatch")
    if engine.parse_time(state.get("activation_boundary_utc")) is None or state.get("safety") != SAFETY:
        raise ValueError("weather-first boundary or safety mismatch")
    return dict(state)


def selected_role(context: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[str | None, str]:
    if context.get("status") != "PROVEN" or context.get("reasons"):
        return None, "transition_context_not_proven"
    verdict = str(context.get("fifth_layer_verdict") or "")
    phase = str(context.get("phase") or "")
    selection = contract["selection"]
    mapping = {
        "HEATING_CONTINUES": (selection["heating_continues_role"], selection["heating_continues_allowed_phases"]),
        "HEATING_LIMITED": (selection["heating_limited_role"], selection["heating_limited_allowed_phases"]),
        "COOLING_STARTED": (selection["cooling_started_role"], selection["cooling_started_allowed_phases"]),
    }
    rule = mapping.get(verdict)
    if rule is None:
        return None, "weather_scenario_not_supported"
    role, phases = rule
    if phase not in phases:
        return None, "weather_scenario_phase_not_allowed"
    if role in selection["forbidden_roles"]:
        raise ValueError("forbidden price-led role selected")
    return str(role), "selected_by_weather_scenario"


def quote_from_receipt(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "token_id": row.get("token_id"),
        "book_hash": row.get("book_hash"),
        "captured_at_utc": row.get("quote_captured_at_utc"),
        "best_ask": row.get("entry_best_ask"),
        "best_bid": row.get("entry_best_bid"),
        "asks_top": list(row.get("entry_asks_top") or []),
        "bids_top": list(row.get("entry_bids_top") or []),
        "order_min_size": row.get("order_min_size"),
    }


def iter_top_level_json_values(path: Path):
    """Yield values from a top-level JSON object without materializing the file."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8") as stream:
        buffer = ""; position = 0; eof = False

        def refill(*, preserve_from: int | None = None) -> None:
            nonlocal buffer, position, eof
            start = position if preserve_from is None else preserve_from
            buffer = buffer[start:] + stream.read(65536)
            position = 0
            eof = len(buffer) == 0 or stream.tell() == path.stat().st_size

        refill(preserve_from=0)
        while position < len(buffer) and buffer[position].isspace(): position += 1
        if position >= len(buffer) or buffer[position] != "{":
            raise ValueError("settlement cache must be a JSON object")
        position += 1
        while True:
            while True:
                while position < len(buffer) and buffer[position].isspace(): position += 1
                if position < len(buffer): break
                if eof: raise ValueError("settlement cache truncated")
                refill()
            if buffer[position] == "}":
                return
            while True:
                try:
                    _, position = decoder.raw_decode(buffer, position); break
                except json.JSONDecodeError:
                    if eof: raise ValueError("settlement cache key invalid")
                    refill()
            while True:
                while position < len(buffer) and buffer[position].isspace(): position += 1
                if position < len(buffer): break
                if eof: raise ValueError("settlement cache truncated after key")
                refill()
            if buffer[position] != ":": raise ValueError("settlement cache missing colon")
            position += 1
            while True:
                while position < len(buffer) and buffer[position].isspace(): position += 1
                value_start = position
                try:
                    value, position = decoder.raw_decode(buffer, position); break
                except json.JSONDecodeError:
                    if eof: raise ValueError("settlement cache value invalid")
                    refill(preserve_from=value_start)
            yield value
            while True:
                while position < len(buffer) and buffer[position].isspace(): position += 1
                if position < len(buffer): break
                if eof: raise ValueError("settlement cache truncated after value")
                refill()
            if buffer[position] == ",": position += 1; continue
            if buffer[position] == "}": return
            raise ValueError("settlement cache missing comma")


def load_token_settlements(path: Path, target_tokens: set[str] | None = None) -> dict[str, tuple[float, str | None]]:
    """Stream exact resolved payouts, optionally retaining only requested tokens."""
    result: dict[str, tuple[float, str | None]] = {}
    wanted = {str(token) for token in (target_tokens or set()) if str(token)}
    if target_tokens is not None and not wanted:
        return result
    for cached in iter_top_level_json_values(path):
        if not isinstance(cached, Mapping):
            continue
        if cached.get("resolution_status") == "resolved":
            closed_at = cached.get("closed_time") or cached.get("checked_at_utc")
            for token, value in (cached.get("token_settlements") or {}).items():
                payout = engine.number(value)
                if payout in {0.0, 1.0} and closed_at and (not wanted or str(token) in wanted):
                    result[str(token)] = (float(payout), str(closed_at))
        event = cached.get("event")
        if not isinstance(event, Mapping):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, Mapping):
                continue
            if not market.get("closed") or str(market.get("umaResolutionStatus") or "").lower() != "resolved":
                continue
            closed_at = market.get("closedTime") or event.get("closedTime")
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                prices = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            if not closed_at or len(tokens) != len(prices):
                continue
            for token, value in zip(tokens, prices):
                payout = engine.number(value)
                if payout in {0.0, 1.0} and (not wanted or str(token) in wanted):
                    result[str(token)] = (float(payout), str(closed_at))
        if wanted and wanted.issubset(result):
            break
    return result


def candidate_from_group(rows: list[Mapping[str, Any]], contract: Mapping[str, Any], boundary: datetime) -> tuple[dict[str, Any] | None, str]:
    by_role = {str(row.get("role") or ""): row for row in rows}
    anchor = by_role.get("current_yes")
    if not anchor:
        return None, "current_yes_anchor_missing"
    signal = engine.parse_time(anchor.get("trigger_observed_at_utc"))
    if signal is None or signal <= boundary:
        return None, "pre_boundary_or_invalid_signal_clock"
    role, reason = selected_role(anchor.get("transition_context") or {}, contract)
    if role is None:
        return None, reason
    row = by_role.get(role)
    if not row:
        return None, "weather_selected_role_missing"
    allowed_reasons = {"order_minimum_not_met"}
    actual_reasons = set(row.get("entry_reasons") or [])
    if actual_reasons - allowed_reasons:
        return None, "selected_role_has_non_sizing_rejection"
    if str(row.get("side") or "") != "YES":
        return None, "selected_role_not_yes"
    current = engine.number(anchor.get("new_max_native")); bucket = engine.number(row.get("bucket_market_unit"))
    if current is None or bucket is None:
        return None, "weather_selected_bucket_delta_mismatch"
    current_c = (current - 32.0) * 5.0 / 9.0 if str(anchor.get("market_unit") or "") == "F" else current
    anchor_interval = anchor.get("bucket_interval_c") or {}
    selected_interval = row.get("bucket_interval_c") or {}
    if not engine.contains(anchor_interval, current_c):
        return None, "current_market_bucket_does_not_contain_station_max"
    if role == "current_yes":
        if not engine.intervals_equal(anchor_interval, selected_interval):
            return None, "weather_selected_bucket_delta_mismatch"
    else:
        anchor_high = engine.number(anchor_interval.get("high"))
        selected_low = engine.number(selected_interval.get("low"))
        if anchor_high is None or selected_low is None or abs(anchor_high - selected_low) > 1e-6:
            return None, "weather_selected_bucket_delta_mismatch"
    quote = quote_from_receipt(row)
    if not quote["asks_top"]:
        return None, "causal_ask_ladder_missing"
    if engine.number(quote.get("best_bid")) is None or not quote["bids_top"]:
        return None, "two_sided_book_missing"
    minimum = engine.number(quote.get("order_min_size"))
    if minimum is None or minimum <= 0:
        return None, "order_minimum_missing"
    cfg = contract["execution"]
    fill = execution.adaptive_minimum_ask_fill(
        quote,
        base_cash_usd=float(cfg["base_cash_usd"]),
        order_min_size=minimum,
        fee_rate=float(cfg["fee_rate"]),
        maximum_total_cost_usd=float(cfg["maximum_total_cost_usd"]),
    )
    if fill.get("fully_filled") is not True:
        return None, "adaptive_fill_incomplete"
    if fill.get("within_total_cost_cap") is not True:
        return None, "adaptive_fill_above_cap"
    average = engine.number(fill.get("average_ask"))
    if average is None or average > float(cfg["maximum_entry_average_ask_for_tp25_feasibility"]):
        return None, "entry_price_cannot_support_tp25"
    station = str(row.get("station") or "").upper(); local_date = str(row.get("local_date") or "")
    if not station or not local_date:
        return None, "station_day_identity_missing"
    return {
        "economic_opportunity_id": f"{station}|{local_date}",
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "signal_observation_id": row.get("observation_id"),
        "request_id": row.get("request_id"),
        "signal_at_utc": signal.isoformat(),
        "weather_scenario": (anchor.get("transition_context") or {}).get("fifth_layer_verdict"),
        "weather_phase": (anchor.get("transition_context") or {}).get("phase"),
        "selected_role": role,
        "target_bucket_market_unit": bucket,
        "target_bucket_label": row.get("bucket_label"),
        "target_token_id": row.get("token_id"),
        "entry_book_hash": row.get("book_hash"),
        "entry_quote_captured_at_utc": row.get("quote_captured_at_utc"),
        "entry_fill": fill,
    }, "eligible"


def make_opportunity(candidate: Mapping[str, Any]) -> dict[str, Any]:
    fill = candidate["entry_fill"]
    target_reached = candidate["selected_role"] == "current_yes"
    exit_lanes = engine.make_exit_lanes()
    if target_reached:
        for lane in exit_lanes.values():
            if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                lane["status"] = "ACTIVE"
    policy = {
        "policy": "WEATHER_FIRST_THEN_BASE_1USD_OR_EXACT_MINIMUM",
        "status": "FILLED",
        "reasons": [],
        "entered_at_utc": candidate["signal_at_utc"],
        "shares": fill["shares"],
        "average_price": fill["average_ask"],
        "entry_cash_usd": fill["cost_usd"],
        "entry_fee_usd": fill["entry_fee_usd"],
        "entry_total_cost_usd": fill["entry_total_cost_usd"],
        "fill_mode": fill["mode"],
        "book_hash": candidate["entry_book_hash"],
        "quote_captured_at_utc": candidate["entry_quote_captured_at_utc"],
        "exit_lanes": exit_lanes,
    }
    return {
        "schema_version": "weather_first_adaptive_opportunity_v1",
        **{key: value for key, value in candidate.items() if key != "entry_fill"},
        "cohort_id": COHORT_ID,
        "status": "OPEN",
        "target_reached_at_utc": candidate["signal_at_utc"] if target_reached else None,
        "execution_policies": {"WEATHER_FIRST_ADAPTIVE": policy},
        "safety": dict(SAFETY),
    }


def exit_engine_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    """Adapt this cohort's frozen fee location to the shared exit engine."""
    execution_cfg = contract.get("execution") or {}
    fee_rate = engine.number(execution_cfg.get("fee_rate"))
    if fee_rate is None or fee_rate < 0:
        raise ValueError("weather-first exit fee contract invalid")
    return {"entry": {"fee_rate": fee_rate}}


def apply_official_token_settlement(
    opportunity: dict[str, Any],
    token_settlements: Mapping[str, tuple[float, str | None]],
    *,
    reference: datetime,
) -> list[dict[str, Any]]:
    """Close this cohort from the exact token payout using its own frozen economics."""
    policy = opportunity["execution_policies"]["WEATHER_FIRST_ADAPTIVE"]
    lane = policy["exit_lanes"]["HOLD_OFFICIAL"]
    if lane.get("status") == "CLOSED_OFFICIAL":
        return []
    settlement = token_settlements.get(str(opportunity.get("target_token_id") or ""))
    if settlement is None:
        return []
    payout, closed_at = settlement
    closed = engine.parse_time(closed_at)
    entered = engine.parse_time(policy.get("entered_at_utc"))
    if payout not in {0.0, 1.0} or closed is None or entered is None:
        return []
    if closed < entered or closed > reference:
        return []
    shares = engine.number(policy.get("shares"))
    total = engine.number(policy.get("entry_total_cost_usd"))
    if shares is None or total is None:
        raise ValueError("weather-first frozen entry economics invalid")
    pnl = shares * payout - total
    lane.update({
        "status": "CLOSED_OFFICIAL",
        "closed_at_utc": closed.isoformat(),
        "winner": payout == 1.0,
        "official_token_payout": payout,
        "realized_pnl_usd": round(pnl, 8),
        "settlement_identity": "EXACT_TARGET_TOKEN",
    })
    opportunity["status"] = "CLOSED_OFFICIAL"
    return [{
        "event": "weather_first_official_hold_closed",
        "execution_policy": "WEATHER_FIRST_ADAPTIVE",
        "pnl_usd": round(pnl, 8),
        "closed_at_utc": closed.isoformat(),
    }]


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, "WEATHER_FIRST_ADAPTIVE")
    official = line["HOLD_OFFICIAL"]
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["closed"] < required:
        reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_case_usd"] <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(),
        "economic_opportunities": len(rows),
        "execution_line": line,
        "official_settlement": official,
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "review": {"status": "COLLECTING", "profit_proven": False, "reasons": reasons},
        "aggregation_contract": {"cross_strategy_totals_forbidden": True, "not_additive_with": contract["reporting"]["not_additive_with"]},
        "last_diagnostics": state.get("last_diagnostics"),
        "safety": dict(SAFETY),
    }


def process_cycle(jump_state: Mapping[str, Any], atomic: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime, new_entries_allowed: bool = True, token_settlements: Mapping[str, tuple[float, str | None]] | None = None) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary is not None
    observations = jump_state.get("observations_by_id") or {}
    processed = set(current.get("processed_observation_ids") or [])
    new_rows = [row for oid, row in observations.items() if oid not in processed and isinstance(row, Mapping)]
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in new_rows:
        groups[str(row.get("request_id") or "")].append(row)
    opportunities = {key: dict(value) for key, value in (current.get("opportunities") or {}).items()}
    events: list[dict[str, Any]] = []; rejections: Counter[str] = Counter(); created = 0
    if new_entries_allowed:
        candidates = []
        for request_id, rows in groups.items():
            if not request_id:
                rejections["request_identity_missing"] += 1; continue
            candidate, reason = candidate_from_group(rows, contract, boundary)
            if candidate is None:
                rejections[reason] += 1
            else:
                candidates.append(candidate)
        for candidate in sorted(candidates, key=lambda item: item["signal_at_utc"]):
            oid = candidate["economic_opportunity_id"]
            if oid in opportunities:
                rejections["station_day_opportunity_already_exists"] += 1; continue
            opportunities[oid] = make_opportunity(candidate); created += 1
            events.append({"event": "weather_first_adaptive_entry_frozen", "economic_opportunity_id": oid, "at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    highs: dict[tuple[str, str], float] = {}
    for row in observations.values():
        if not isinstance(row, Mapping): continue
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        high = engine.number(row.get("new_max_native"))
        if all(key) and high is not None: highs[key] = max(highs.get(key, high), high)
    for oid, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        if high is not None and high >= float(opportunity["target_bucket_market_unit"]) and opportunity.get("target_reached_at_utc") is None:
            opportunity["target_reached_at_utc"] = reference.isoformat()
            for existing_policy in opportunity.get("execution_policies", {}).values():
                for lane in existing_policy.get("exit_lanes", {}).values():
                    if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                        lane["status"] = "ACTIVE"
            events.append({"event": "weather_first_target_reached", "economic_opportunity_id": oid, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        policy = opportunity["execution_policies"]["WEATHER_FIRST_ADAPTIVE"]
        if opportunity.get("target_reached_at_utc"):
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                    lane["status"] = "ACTIVE"
            for event in engine.update_tp_lanes(policy, quote, exit_engine_contract(contract)):
                events.append({**event, "economic_opportunity_id": oid, "cohort_id": COHORT_ID})
        for event in apply_official_token_settlement(
            opportunity, token_settlements or {}, reference=reference
        ):
            events.append({**event, "economic_opportunity_id": oid, "cohort_id": COHORT_ID})
    next_state = seal({
        **unsigned(current),
        "processed_observation_ids": sorted(set(processed) | {str(key) for key in observations}),
        "opportunities": opportunities,
        "last_diagnostics": {"status": "PROCESSED", "new_observations": len(new_rows), "new_opportunities": created, "rejection_counts": dict(sorted(rejections.items()))},
        "updated_at_utc": reference.isoformat(),
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY",
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_first_adaptive_bridge_v1.json")
    parser.add_argument("--jump-state", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1/state.json")
    parser.add_argument("--jump-journal-dir", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_first_adaptive_bridge_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, sha = load_contract(args.contract)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite weather-first bridge state")
        jump_state = {"observations_by_id": {
            observation_id: {} for observation_id in load_all_jump_journal_ids(args.jump_journal_dir)
        }}
        state = initialize_state(sha, jump_state, reference=now)
        engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY})); return 0
    current_state = engine.read_json(state_path)
    boundary = engine.parse_time(current_state.get("activation_boundary_utc"))
    if boundary is None:
        raise ValueError("weather-first activation boundary invalid")
    jump_state = {"observations_by_id": load_jump_journal_rows(
        args.jump_journal_dir,
        boundary=boundary,
        processed_ids=set(current_state.get("processed_observation_ids") or []),
    )}
    target_tokens = {
        str(row.get("target_token_id") or "")
        for row in (current_state.get("opportunities") or {}).values()
        if isinstance(row, Mapping) and row.get("status") != "CLOSED_OFFICIAL"
    }
    state, report, events = process_cycle(
        jump_state, engine.read_json(args.atomic), current_state, contract, sha,
        reference=now, new_entries_allowed=not args.closeout_only,
        token_settlements=load_token_settlements(args.settlement_cache, target_tokens),
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", report)
    print(engine.canonical({"journal_events": len(events), "economic_opportunities": report["economic_opportunities"], **SAFETY})); return 0


if __name__ == "__main__":
    raise SystemExit(main())
