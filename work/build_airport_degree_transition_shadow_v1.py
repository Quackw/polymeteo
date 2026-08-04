#!/usr/bin/env python3
"""Build and persist Airport Degree Transition Shadow v1."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.airport_degree_transition_shadow_v1 import (  # noqa: E402
    STRATEGIES,
    build_airport_transition_event,
    quote_freshness,
    sell_to_bids,
)
from core.degree_transition_shadow_contract import taker_fee  # noqa: E402


DEFAULT_ATOMIC = ROOT / "outputs/atomic_probability_passport/latest.json"
DEFAULT_TIMING = ROOT / "outputs/peak_timing_shadow_v2/state.json"
DEFAULT_OUTPUT = ROOT / "outputs/airport_degree_transition_shadow_v1/latest.json"
DEFAULT_HEALTH = ROOT / "outputs/airport_degree_transition_shadow_v1/health.json"
DEFAULT_STATE = ROOT / "outputs/airport_degree_transition_shadow_v1/state.json"
DEFAULT_JOURNAL = ROOT / "outputs/airport_degree_transition_shadow_v1/journal"


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _canonical(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _quote_index(raw_event: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for quote in raw_event.get("market_ladder") or []:
        if isinstance(quote, Mapping) and quote.get("token_id"):
            result[str(quote["token_id"])] = dict(quote)
    return result


def _position_scenarios(position: Mapping[str, Any], quote: Mapping[str, Any], *, fee_rate: float) -> dict[str, Any]:
    shares = float(position.get("shares") or 0.0)
    sold = sell_to_bids(quote, shares)
    if not sold["fully_filled"]:
        return {
            "quick_exit": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "stake_recovery": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "partial_25_percent": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
        }
    bid = float(sold["average_bid"])
    fee = taker_fee(shares, bid, fee_rate)
    entry_cost = float(position.get("stake_usd") or 0.0) + float(position.get("entry_fee_usd") or 0.0)
    net = float(sold["proceeds_usd"]) - fee
    recover_shares = min(shares, entry_cost / bid) if bid > 0 else shares
    recover_fee = taker_fee(recover_shares, bid, fee_rate)
    partial_shares = shares * 0.25
    partial_fee = taker_fee(partial_shares, bid, fee_rate)
    return {
        "quick_exit": {
            "status": "executable", "net_proceeds_usd": round(net, 8),
            "realized_pnl_usd": round(net - entry_cost, 8),
        },
        "stake_recovery": {
            "status": "executable", "shares_sold": round(recover_shares, 8),
            "net_proceeds_usd": round(recover_shares * bid - recover_fee, 8),
            "shares_retained": round(shares - recover_shares, 8),
        },
        "partial_25_percent": {
            "status": "executable", "shares_sold": round(partial_shares, 8),
            "net_proceeds_usd": round(partial_shares * bid - partial_fee, 8),
            "shares_retained": round(shares - partial_shares, 8),
        },
        "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
    }


def apply_combined_portfolio(
    built_events: list[dict[str, Any]],
    raw_events: list[dict[str, Any]],
    state: dict[str, Any],
    *,
    fee_rate: float,
) -> list[dict[str, Any]]:
    state.setdefault("cash_usd", 100.0)
    active = state.setdefault("active_positions", {})
    actions: list[dict[str, Any]] = []
    raw_index = {
        (str(row.get("icao") or "").upper(), str(row.get("local_date") or "")): row
        for row in raw_events
    }
    for event in built_events:
        key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
        raw = raw_index.get((str(event.get("icao") or "").upper(), str(event.get("local_date") or "")), {})
        quotes = _quote_index(raw)
        current = active.get(key)
        selection = event.get("single_monetary_shadow_selection")
        event["lifecycle_scenarios"] = None
        if current:
            old_quote = quotes.get(str(current.get("token_id") or ""))
            if old_quote:
                event["lifecycle_scenarios"] = _position_scenarios(current, old_quote, fee_rate=fee_rate)
            else:
                event["lifecycle_scenarios"] = {
                    "status": "NO_EVIDENCE", "reason": "active_token_book_missing",
                    "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
                }
        if not selection:
            actions.append({"exposure_key": key, "action": "OBSERVE", "reason": "no_positive_executable_selection"})
            continue
        token = str(selection.get("token_id") or "")
        economics = selection.get("economics") or {}
        if not token:
            actions.append({"exposure_key": key, "action": "NO_EVIDENCE", "reason": "selected_token_missing"})
            continue
        if current is None:
            principal = float(economics.get("allocated_stake_usd") or 0.0)
            total = principal + float(economics.get("entry_fee_usd") or 0.0)
            if float(state["cash_usd"]) < total:
                actions.append({"exposure_key": key, "action": "NO_EVIDENCE", "reason": "paper_cash_insufficient"})
                continue
            state["cash_usd"] = float(state["cash_usd"]) - total
            active[key] = {
                "token_id": token,
                "strategy": selection.get("strategy"),
                "role": selection.get("role"),
                "bucket_label": selection.get("bucket_label"),
                "side": selection.get("side"),
                "shares": economics.get("shares"),
                "stake_usd": principal,
                "entry_fee_usd": economics.get("entry_fee_usd"),
                "entry_average_ask": (economics.get("fill") or {}).get("average_ask"),
                "opened_at_utc": event.get("captured_at_utc"),
                "capture_generation_id": event.get("capture_generation_id"),
            }
            actions.append({"exposure_key": key, "action": "OPEN", "token_id": token, "strategy": selection.get("strategy")})
            continue
        if str(current.get("token_id")) == token:
            actions.append({"exposure_key": key, "action": "HOLD", "token_id": token})
            continue
        old_quote = quotes.get(str(current.get("token_id") or ""))
        if not old_quote:
            actions.append({"exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE", "reason": "active_token_book_missing"})
            continue
        capture = datetime.fromisoformat(str(event.get("captured_at_utc")).replace("Z", "+00:00")) if event.get("captured_at_utc") else None
        freshness = quote_freshness(old_quote, capture_at=capture)
        sold = sell_to_bids(old_quote, float(current.get("shares") or 0.0))
        if freshness["status"] != "fresh" or not sold["fully_filled"]:
            reason = freshness["status"] if freshness["status"] != "fresh" else "missing_or_insufficient_exit_bid"
            actions.append({"exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE", "reason": reason})
            continue
        old_probability = None
        for row in event.get("joint_probability_surface", {}).get("rows", []):
            if str(row.get("bucket_label")) == str(current.get("bucket_label")):
                old_probability = float(row.get("probability") or 0.0)
                if str(current.get("side")) == "NO":
                    old_probability = 1.0 - old_probability
                break
        hold_expected = (old_probability * float(current.get("shares") or 0.0)) if old_probability is not None else None
        exit_fee = taker_fee(float(current.get("shares") or 0.0), float(sold.get("average_bid") or 0.0), fee_rate)
        sale_net = float(sold["proceeds_usd"]) - exit_fee
        new_principal = float(economics.get("allocated_stake_usd") or 0.0)
        new_expected_payout = (
            float(selection.get("probability") or 0.0) * float(economics.get("shares") or 0.0)
        )
        switch_terminal = sale_net - new_principal - float(economics.get("entry_fee_usd") or 0.0) + new_expected_payout
        if hold_expected is None or switch_terminal <= hold_expected:
            actions.append({
                "exposure_key": key, "action": "HOLD", "reason": "switch_does_not_cover_real_exit_and_entry_cost",
                "hold_expected_value_usd": hold_expected, "switch_expected_increment_usd": round(switch_terminal, 8),
            })
            continue
        total_needed = new_principal + float(economics.get("entry_fee_usd") or 0.0)
        if float(state["cash_usd"]) + sale_net < total_needed:
            actions.append({"exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE", "reason": "paper_cash_insufficient_after_sale"})
            continue
        state["cash_usd"] = float(state["cash_usd"]) + sale_net - total_needed
        active[key] = {
            "token_id": token, "strategy": selection.get("strategy"),
            "role": selection.get("role"), "bucket_label": selection.get("bucket_label"),
            "side": selection.get("side"), "shares": economics.get("shares"),
            "stake_usd": new_principal, "entry_fee_usd": economics.get("entry_fee_usd"),
            "entry_average_ask": (economics.get("fill") or {}).get("average_ask"),
            "opened_at_utc": event.get("captured_at_utc"),
            "capture_generation_id": event.get("capture_generation_id"),
            "replaced_token_id": current.get("token_id"),
        }
        actions.append({
            "exposure_key": key, "action": "REPLACE", "sold_token_id": current.get("token_id"),
            "bought_token_id": token, "sale_net_usd": round(sale_net, 8),
            "switch_expected_increment_usd": round(switch_terminal, 8),
        })
    state["cash_usd"] = round(float(state["cash_usd"]), 10)
    return actions


def build_health(payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    events = payload.get("events") or []
    invariants: list[dict[str, Any]] = []
    def add(name: str, status: str, reason: str) -> None:
        invariants.append({"invariant": name, "status": status, "reason": reason})
    generation = payload.get("capture_generation_id")
    add("atomic_capture_generation", "PROVEN" if generation else "BROKEN", "one board generation present" if generation else "capture_generation_id missing")
    broken_mass = [
        e.get("icao") for e in events
        if (e.get("joint_probability_surface") or {}).get("status") == "available"
        and abs(float((e.get("joint_probability_surface") or {}).get("total_probability_mass") or 0.0) - 1.0) > 1e-6
    ]
    missing_surface = [
        e.get("icao") for e in events
        if (e.get("joint_probability_surface") or {}).get("status") != "available"
    ]
    if broken_mass:
        add("mutually_exclusive_probability_mass", "BROKEN", f"bad mass: {broken_mass}")
    elif missing_surface:
        add(
            "mutually_exclusive_probability_mass", "NO_EVIDENCE",
            f"surface unavailable: {missing_surface}",
        )
    else:
        add("mutually_exclusive_probability_mass", "PROVEN", "all surfaces sum to one")
    missing_strategies = [e.get("icao") for e in events if set((e.get("strategy_observations") or {}).keys()) != set(STRATEGIES)]
    add("six_strategy_observers", "PROVEN" if not missing_strategies else "BROKEN", "all observers retained" if not missing_strategies else f"missing observers: {missing_strategies}")
    duplicate_keys = len(state.get("active_positions") or {}) != len(set((state.get("active_positions") or {}).keys()))
    add("one_monetary_position_per_station_date", "BROKEN" if duplicate_keys else "PROVEN", "unique exposure keys")
    stale_executable = []
    fabricated_bids = []
    for event in events:
        for candidate in event.get("strategy_candidates") or []:
            econ = candidate.get("economics") or {}
            if (econ.get("freshness") or {}).get("status") == "stale_quote" and econ.get("entry_status") == "executable":
                stale_executable.append(event.get("icao"))
            if candidate.get("quote", {}).get("best_bid") is None and econ.get("exit_status") == "executable":
                fabricated_bids.append(event.get("icao"))
    add("stale_over_5m_not_executable", "PROVEN" if not stale_executable else "BROKEN", "stale quotes retained but not executable" if not stale_executable else f"violations: {stale_executable}")
    add("missing_bid_not_fabricated", "PROVEN" if not fabricated_bids else "BROKEN", "missing bids remain explicit" if not fabricated_bids else f"violations: {fabricated_bids}")
    source_missing = sum(event.get("source_status") != "complete" for event in events)
    add("source_aligned_weather", "PROVEN" if events and source_missing == 0 else "NO_EVIDENCE", f"complete={len(events)-source_missing}/{len(events)}")
    official = sum((event.get("weather") or {}).get("official_final_c") is not None for event in events)
    add("official_outcome_join", "PROVEN" if events and official == len(events) else "NO_EVIDENCE", f"official_final={official}/{len(events)}")
    statuses = {row["status"] for row in invariants}
    overall = "BROKEN" if "BROKEN" in statuses else "NO_EVIDENCE" if "NO_EVIDENCE" in statuses else "PROVEN"
    return {
        "schema_version": "airport_degree_transition_shadow_health_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "invariants": invariants,
        "no_silent_green": True,
        "safety": payload.get("safety"),
    }


def append_journal(payload: Mapping[str, Any], journal_dir: Path) -> dict[str, Any]:
    material = {
        "capture_generation_id": payload.get("capture_generation_id"),
        "events": payload.get("events"),
        "portfolio_actions": payload.get("portfolio_actions"),
    }
    record_id = hashlib.sha256(_canonical(material).encode()).hexdigest()
    day = str(payload.get("generated_at_utc") or "")[:10] or datetime.now(timezone.utc).date().isoformat()
    path = journal_dir / f"airport_degree_transition_{day}.jsonl"
    journal_dir.mkdir(parents=True, exist_ok=True)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                if json.loads(line).get("record_id") == record_id:
                    return {"status": "already_recorded", "record_id": record_id, "path": str(path)}
            except json.JSONDecodeError:
                continue
    record = {"record_id": record_id, **material, "safety": payload.get("safety")}
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
        stream.write(_canonical(record) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    return {"status": "appended", "record_id": record_id, "path": str(path)}


def build_payload(
    atomic: dict[str, Any], timing: dict[str, Any], state: dict[str, Any],
    *, stake_usd: float, fee_rate: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    timing_rows = timing.get("rows") if isinstance(timing.get("rows"), list) else []
    timing_index = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or "")): row
        for row in timing_rows if isinstance(row, dict)
    }
    previous = state.get("previous_events") if isinstance(state.get("previous_events"), dict) else {}
    raw_events = [row for row in atomic.get("events") or [] if isinstance(row, dict)]
    events = []
    for raw in raw_events:
        key = f"{str(raw.get('icao') or '').upper()}|{raw.get('local_date') or ''}"
        events.append(build_airport_transition_event(
            raw,
            peak_timing=timing_index.get((str(raw.get("icao") or "").upper(), str(raw.get("local_date") or ""))),
            previous_event=previous.get(key), stake_usd=stake_usd, fee_rate=fee_rate,
        ))
    actions = apply_combined_portfolio(events, raw_events, state, fee_rate=fee_rate)
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "schema_version": "airport_degree_transition_shadow_board_v1",
        "generated_at_utc": generated,
        "capture_generation_id": atomic.get("capture_generation_id"),
        "source_probability_formula_version": atomic.get("probability_formula_version"),
        "events": events,
        "strategy_ledgers": {
            strategy: [
                event["strategy_observations"][strategy]
                for event in events
            ] for strategy in STRATEGIES
        },
        "portfolio_actions": actions,
        "combined_portfolio": {
            "cash_usd": state.get("cash_usd"),
            "active_positions": state.get("active_positions"),
            "one_position_per_station_date": True,
        },
        "summary": {
            "events": len(events),
            "strategy_observations": len(events) * len(STRATEGIES),
            "observed_strategy_signals": sum(
                row["status"] == "OBSERVED"
                for event in events for row in event["strategy_observations"].values()
            ),
            "monetary_selections": sum(event.get("single_monetary_shadow_selection") is not None for event in events),
            "active_positions": len(state.get("active_positions") or {}),
        },
        "change_gate": {
            "status": "SHADOW_ONLY",
            "requires_causal_replay": True,
            "requires_negative_set": True,
            "requires_new_official_closures": 20,
            "requires_independent_days": 3,
            "paper_version_promotion_allowed": False,
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True, "shadow_only": True, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }
    state.update({
        "schema_version": "airport_degree_transition_shadow_state_v1",
        "updated_at_utc": generated,
        "last_capture_generation_id": atomic.get("capture_generation_id"),
        "previous_events": {
            f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}": {
                "current_bucket_label": event.get("current_bucket_label"),
                "captured_at_utc": event.get("captured_at_utc"),
                "capture_generation_id": event.get("capture_generation_id"),
            } for event in events
        },
        "safety": payload["safety"],
    })
    return payload, state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic", type=Path, default=DEFAULT_ATOMIC)
    parser.add_argument("--timing", type=Path, default=DEFAULT_TIMING)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--health", type=Path, default=DEFAULT_HEALTH)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--journal-dir", type=Path, default=DEFAULT_JOURNAL)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    atomic, timing, state = read_json(args.atomic), read_json(args.timing), read_json(args.state)
    payload, state = build_payload(atomic, timing, state, stake_usd=args.stake_usd, fee_rate=args.fee_rate)
    payload["journal"] = append_journal(payload, args.journal_dir)
    health = build_health(payload, state)
    payload["health_status"] = health["overall_status"]
    atomic_json(args.state, state)
    atomic_json(args.health, health)
    atomic_json(args.output, payload)
    print(json.dumps({**payload["summary"], "health": health["overall_status"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
