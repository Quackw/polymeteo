#!/usr/bin/env python3
"""Observe real executable exit/replacement economics without moving paper money.

The source-aligned v12 journal remains the authoritative observation archive.
This observer only keeps the latest mark for each station/date and durable
selection-transition receipts.  It never changes a selection, opens a paper
position, sends Telegram, or submits an order.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.airport_degree_transition_shadow_v1 import (
    quote_freshness,
    sell_to_bids,
)
from core.degree_transition_shadow_contract import taker_fee


SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def quote_for_token(event: Mapping[str, Any], token_id: str) -> dict[str, Any] | None:
    for alternative in (event.get("alternatives") or {}).values():
        if not isinstance(alternative, Mapping):
            continue
        quote = alternative.get("quote")
        if isinstance(quote, Mapping) and str(quote.get("token_id") or "") == token_id:
            return dict(quote)
    event_generation = str(event.get("capture_generation_id") or "")
    for quote in event.get("retained_position_quotes") or []:
        if not isinstance(quote, Mapping):
            continue
        if str(quote.get("token_id") or "") != token_id:
            continue
        # A retained quote is useful only when it was captured atomically with
        # this decision event.  Older or cross-generation books remain visible
        # in the source archive but cannot prove executable economics here.
        if (
            not event_generation
            or str(quote.get("capture_generation_id") or "") != event_generation
            or quote.get("decision_influence") is not False
        ):
            continue
        return dict(quote)
    return None


def selected_snapshot(
    event: Mapping[str, Any], *, selected_at_utc: str
) -> dict[str, Any] | None:
    selection = event.get("single_monetary_shadow_selection")
    if not isinstance(selection, Mapping):
        return None
    role = str(selection.get("role") or "")
    alternative = (event.get("alternatives") or {}).get(role)
    if not isinstance(alternative, Mapping):
        return None
    quote = alternative.get("quote")
    execution = alternative.get("execution")
    if not isinstance(quote, Mapping) or not isinstance(execution, Mapping):
        return None
    token_id = str(quote.get("token_id") or "")
    shares = execution.get("shares")
    average_ask = execution.get("average_executable_ask")
    if shares is None or average_ask is None or not token_id:
        return None
    return {
        "token_id": token_id,
        "role": role,
        "side": selection.get("side"),
        "bucket_label": selection.get("bucket_label"),
        "weather_probability": alternative.get("weather_probability"),
        "expected_settlement_pnl_usd": selection.get(
            "expected_settlement_pnl_usd"
        ),
        "shares": float(shares),
        "stake_usd": float(execution.get("stake_usd") or 1.0),
        "entry_fee_usd": float(execution.get("entry_fee_usd") or 0.0),
        "entry_average_ask": float(average_ask),
        "entry_ask_depth_usd": quote.get("ask_depth_usd"),
        "entry_spread": quote.get("spread"),
        "selected_at_utc": selected_at_utc,
        "capture_generation_id": event.get("capture_generation_id"),
    }


def exit_mark(
    previous: Mapping[str, Any],
    event: Mapping[str, Any],
    *,
    decision_at: datetime | None,
    fee_rate: float,
    maximum_quote_age_seconds: float,
) -> dict[str, Any]:
    quote = quote_for_token(event, str(previous.get("token_id") or ""))
    if quote is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "previous_token_not_in_current_four_role_capture",
            "missing_bid": None,
        }
    freshness = quote_freshness(
        quote,
        capture_at=decision_at,
        max_age_seconds=maximum_quote_age_seconds,
    )
    shares = float(previous.get("shares") or 0.0)
    sold = sell_to_bids(quote, shares)
    base = {
        "best_bid": quote.get("best_bid"),
        "bid_depth_usd": quote.get("bid_depth_usd"),
        "spread": quote.get("spread"),
        "freshness": freshness,
        "fill": sold,
        "missing_bid": bool(sold.get("missing_bid")),
    }
    if freshness.get("status") != "fresh":
        return {
            **base,
            "status": "NO_EVIDENCE",
            "reason": str(freshness.get("status")),
        }
    if not sold.get("fully_filled"):
        return {
            **base,
            "status": "NO_EVIDENCE",
            "reason": (
                "missing_bid" if sold.get("missing_bid")
                else "insufficient_bid_depth"
            ),
        }
    average_bid = float(sold.get("average_bid") or 0.0)
    exit_fee = taker_fee(shares, average_bid, fee_rate)
    sale_net = float(sold.get("proceeds_usd") or 0.0) - exit_fee
    entry_cost = float(previous.get("stake_usd") or 0.0) + float(
        previous.get("entry_fee_usd") or 0.0
    )
    return {
        **base,
        "status": "PROVEN",
        "reason": "fresh_full_bid_exit",
        "exit_fee_usd": round(exit_fee, 8),
        "sale_net_usd": round(sale_net, 8),
        "entry_cost_usd": round(entry_cost, 8),
        "exit_pnl_after_costs_usd": round(sale_net - entry_cost, 8),
    }


def replacement_mark(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
    event: Mapping[str, Any],
    *,
    decision_at: datetime | None,
    stake_usd: float,
    fee_rate: float,
    maximum_quote_age_seconds: float,
) -> dict[str, Any]:
    exited = exit_mark(
        previous,
        event,
        decision_at=decision_at,
        fee_rate=fee_rate,
        maximum_quote_age_seconds=maximum_quote_age_seconds,
    )
    new_quote = quote_for_token(event, str(current.get("token_id") or ""))
    if new_quote is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "new_selected_token_quote_missing",
            "old_exit": exited,
        }
    freshness = quote_freshness(
        new_quote,
        capture_at=decision_at,
        max_age_seconds=maximum_quote_age_seconds,
    )
    bought = {
        "fully_filled": (
            float(current.get("shares") or 0.0) > 0.0
            and float(current.get("entry_average_ask") or 0.0) > 0.0
        ),
        "budget_requested_usd": stake_usd,
        "cost_usd": float(current.get("stake_usd") or 0.0),
        "shares": float(current.get("shares") or 0.0),
        "average_ask": current.get("entry_average_ask"),
    }
    entry = {
        "best_ask": new_quote.get("best_ask"),
        "ask_depth_usd": new_quote.get("ask_depth_usd"),
        "spread": new_quote.get("spread"),
        "freshness": freshness,
        "fill": bought,
    }
    if exited.get("status") != "PROVEN":
        return {
            "status": "NO_EVIDENCE",
            "reason": f"old_exit_{exited.get('reason')}",
            "old_exit": exited,
            "new_entry": entry,
        }
    if freshness.get("status") != "fresh":
        return {
            "status": "NO_EVIDENCE",
            "reason": f"new_entry_{freshness.get('status')}",
            "old_exit": exited,
            "new_entry": entry,
        }
    if not bought.get("fully_filled"):
        return {
            "status": "NO_EVIDENCE",
            "reason": "new_entry_missing_or_insufficient_ask_depth",
            "old_exit": exited,
            "new_entry": entry,
        }
    new_entry_fee = float(current.get("entry_fee_usd") or 0.0)
    old_entry_cost = float(exited.get("entry_cost_usd") or 0.0)
    sale_net = float(exited.get("sale_net_usd") or 0.0)
    replacement_realized = sale_net - old_entry_cost
    return {
        "status": "PROVEN",
        "reason": "fresh_full_exit_and_entry",
        "old_exit": exited,
        "new_entry": {
            **entry,
            "entry_fee_usd": round(new_entry_fee, 8),
            "entry_cost_usd": round(stake_usd + new_entry_fee, 8),
        },
        "replacement_realized_pnl_usd": round(replacement_realized, 8),
        "switch_friction_usd": round(
            max(old_entry_cost - sale_net, 0.0) + new_entry_fee, 8
        ),
    }


def iter_new_records(
    journal_dir: Path,
    offsets: dict[str, int],
    identities: dict[str, dict[str, int]],
    *,
    freeze: datetime,
) -> Iterable[dict[str, Any]]:
    freeze_date = freeze.date().isoformat()
    for path in sorted(journal_dir.glob("decisions_*.jsonl")):
        date_part = path.stem.removeprefix("decisions_")
        key = str(path.resolve())
        stat = path.stat()
        size = stat.st_size
        identity = {"device": int(stat.st_dev), "inode": int(stat.st_ino)}
        if identities.get(key) != identity:
            offsets[key] = 0
            identities[key] = identity
        if date_part < freeze_date:
            offsets[key] = size
            continue
        offset = min(int(offsets.get(key) or 0), size)
        with path.open("r", encoding="utf-8") as handle:
            handle.seek(offset)
            while True:
                line = handle.readline()
                if not line:
                    break
                offsets[key] = handle.tell()
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    yield {"_integrity_error": "malformed_source_journal_row"}
                    continue
                generated = parse_time(record.get("board_generated_at_utc"))
                if generated is not None and generated >= freeze:
                    yield record


def frozen_first_selection_inputs(
    forward_score: Mapping[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return immutable first-entry receipts from the scored forward cohort."""

    result: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    cases = ((forward_score or {}).get("forward") or {}).get("cases") or []
    for case in cases:
        if not isinstance(case, Mapping):
            continue
        station = str(case.get("station") or "").upper()
        local_date = str(case.get("market_date") or "")
        event = case.get("event") if isinstance(case.get("event"), Mapping) else {}
        selection = event.get("single_monetary_shadow_selection")
        evidence = event.get("decision_evidence")
        if not station or not local_date or not isinstance(selection, Mapping):
            continue
        if not isinstance(evidence, Mapping):
            errors.append(f"missing_decision_evidence:{station}|{local_date}")
            continue
        expected_hash = str(evidence.get("evidence_sha256") or "")
        evidence_material = dict(evidence)
        evidence_material.pop("evidence_sha256", None)
        actual_hash = hashlib.sha256(
            canonical(evidence_material).encode("utf-8")
        ).hexdigest()
        required_roles = {
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        }
        alternatives = evidence.get("alternatives")
        if (
            not expected_hash
            or expected_hash != actual_hash
            or evidence.get("all_observations_retained") is not True
            or not isinstance(alternatives, Mapping)
            or not required_roles.issubset(alternatives)
        ):
            errors.append(f"invalid_decision_evidence:{station}|{local_date}")
            continue
        role = str(selection.get("role") or "")
        alternative = alternatives.get(role)
        if not isinstance(alternative, Mapping):
            continue
        quote = alternative.get("quote")
        execution = alternative.get("execution")
        if not isinstance(quote, Mapping) or not isinstance(execution, Mapping):
            continue
        token_id = str(quote.get("token_id") or "")
        shares = execution.get("shares")
        average_ask = execution.get("average_executable_ask")
        if not token_id or shares is None or average_ask is None:
            continue
        timing = evidence.get("timing_passport") or {}
        source = evidence.get("source_integrity") or {}
        result[f"{station}|{local_date}"] = {
            "token_id": token_id,
            "role": role,
            "side": selection.get("side"),
            "bucket_label": selection.get("bucket_label"),
            "weather_probability": alternative.get("weather_probability"),
            "expected_settlement_pnl_usd": selection.get(
                "expected_settlement_pnl_usd"
            ),
            "shares": float(shares),
            "stake_usd": float(execution.get("stake_usd") or 1.0),
            "entry_fee_usd": float(execution.get("entry_fee_usd") or 0.0),
            "entry_average_ask": float(average_ask),
            "entry_best_ask": quote.get("best_ask"),
            "entry_best_bid": quote.get("best_bid"),
            "entry_ask_depth_usd": quote.get("ask_depth_usd"),
            "entry_bid_depth_usd": quote.get("bid_depth_usd"),
            "entry_spread": quote.get("spread"),
            "entry_two_sided_book_status": execution.get(
                "two_sided_book_status"
            ),
            "selected_at_utc": case.get("selected_at_utc"),
            "capture_generation_id": case.get("capture_generation_id"),
            "minutes_to_p10": (timing.get("minutes_to_peak") or {}).get("p10"),
            "entry_source_status": source.get("status"),
            "entry_source_code": source.get("code"),
            "entry_operational_running_daily_max_c": source.get(
                "operational_running_daily_max_c"
            ),
            "entry_official_history_running_daily_max_c": source.get(
                "official_history_running_daily_max_c"
            ),
            "decision_influence": False,
        }
    return result, errors


def frozen_first_selections(
    forward_score: Mapping[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    return frozen_first_selection_inputs(forward_score)[0]


def observe(
    *,
    config: Mapping[str, Any],
    journal_dir: Path,
    state: dict[str, Any],
    first_selections: Mapping[str, Mapping[str, Any]] | None = None,
    first_selection_integrity_errors: Iterable[str] = (),
    city_health: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    freeze = parse_time(config.get("frozen_at_utc"))
    if freeze is None:
        raise ValueError("frozen_at_utc is required")
    migrated_from: dict[str, Any] | None = None
    schema = state.get("schema_version") if state else None
    if state and schema not in {
        "v12_replacement_economics_observer_state_v2",
        "v12_replacement_economics_observer_state_v3",
    }:
        migrated_from = {
            "schema_version": state.get("schema_version"),
            "counts": dict(state.get("counts") or {}),
            "reason": "replay_with_authoritative_selection_events_field",
        }
        state = {}
    offsets = dict(state.get("offsets") or {})
    identities = dict(state.get("file_identities") or {})
    previous = dict(state.get("previous_selection_by_station_date") or {})
    latest_exit = dict(state.get("latest_exit_by_station_date") or {})
    frozen_entries = dict(state.get("frozen_first_selection_by_station_date") or {})
    frozen_exits = dict(
        state.get("latest_frozen_first_selection_exit_by_station_date") or {}
    )
    frozen_replacements = dict(
        state.get("latest_frozen_first_selection_replacement_by_station_date")
        or {}
    )
    last_proven_frozen_exits = dict(
        state.get("last_proven_frozen_first_selection_exit_by_station_date")
        or {}
    )
    last_proven_frozen_replacements = dict(
        state.get(
            "last_proven_frozen_first_selection_replacement_by_station_date"
        ) or {}
    )
    transitions = list(state.get("selection_transitions") or [])
    counts = dict(state.get("counts") or {})
    for name in (
        "source_records",
        "selected_events",
        "same_selection_marks",
        "selection_transitions",
        "proven_full_exits",
        "proven_replacements",
        "missing_bids",
        "stale_quotes",
        "integrity_errors",
        "frozen_first_selection_exit_marks",
        "proven_frozen_first_selection_exits",
        "proven_frozen_first_selection_replacements",
    ):
        counts[name] = int(counts.get(name) or 0)

    for key, receipt in (first_selections or {}).items():
        prior = frozen_entries.get(key)
        if isinstance(prior, Mapping):
            if canonical(prior) != canonical(receipt):
                counts["integrity_errors"] += 1
            continue
        frozen_entries[key] = dict(receipt)
    persisted_first_errors = set(
        state.get("first_selection_integrity_errors") or []
    )
    incoming_first_errors = {str(error) for error in first_selection_integrity_errors}
    counts["integrity_errors"] += len(
        incoming_first_errors - persisted_first_errors
    )
    persisted_first_errors.update(incoming_first_errors)

    for record in iter_new_records(
        journal_dir, offsets, identities, freeze=freeze
    ):
        if record.get("_integrity_error"):
            counts["integrity_errors"] += 1
            continue
        counts["source_records"] += 1
        selected_at = str(record.get("board_generated_at_utc") or "")
        decision_at = parse_time(selected_at)
        events = record.get("selection_events")
        if not isinstance(events, list):
            # Retain compatibility with the small pre-production fixture only;
            # the authoritative v12 journal uses selection_events.
            events = record.get("events") or []
        position_events = record.get("position_observation_events")
        if isinstance(position_events, list):
            events = [*events, *position_events]
        for event in events:
            if not isinstance(event, Mapping):
                continue
            key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date')}"
            current = selected_snapshot(event, selected_at_utc=selected_at)
            frozen = frozen_entries.get(key)
            frozen_selected_at = (
                parse_time(frozen.get("selected_at_utc"))
                if isinstance(frozen, Mapping)
                else None
            )
            if (
                isinstance(frozen, Mapping)
                and decision_at is not None
                and frozen_selected_at is not None
                and decision_at > frozen_selected_at
            ):
                marked = exit_mark(
                    frozen,
                    event,
                    decision_at=decision_at,
                    fee_rate=float(config.get("fee_rate") or 0.0),
                    maximum_quote_age_seconds=float(
                        config.get("maximum_quote_age_seconds") or 300.0
                    ),
                )
                counts["frozen_first_selection_exit_marks"] += 1
                if marked.get("status") == "PROVEN":
                    counts["proven_frozen_first_selection_exits"] += 1
                exit_receipt = {
                    "station_date": key,
                    "observed_at_utc": selected_at,
                    "token_id": frozen.get("token_id"),
                    "bucket_label": frozen.get("bucket_label"),
                    **marked,
                }
                frozen_exits[key] = exit_receipt
                if marked.get("status") == "PROVEN":
                    last_proven_frozen_exits[key] = exit_receipt
                if (
                    current is not None
                    and str(current.get("token_id") or "")
                    != str(frozen.get("token_id") or "")
                ):
                    economics = replacement_mark(
                        frozen,
                        current,
                        event,
                        decision_at=decision_at,
                        stake_usd=float(config.get("stake_usd") or 1.0),
                        fee_rate=float(config.get("fee_rate") or 0.0),
                        maximum_quote_age_seconds=float(
                            config.get("maximum_quote_age_seconds") or 300.0
                        ),
                    )
                    if economics.get("status") == "PROVEN":
                        counts[
                            "proven_frozen_first_selection_replacements"
                        ] += 1
                    replacement_receipt = {
                        "station_date": key,
                        "observed_at_utc": selected_at,
                        "capture_generation_id": event.get(
                            "capture_generation_id"
                        ),
                        "old_selection": frozen,
                        "new_selection": current,
                        "replacement_economics": economics,
                        "decision_influence": False,
                    }
                    frozen_replacements[key] = replacement_receipt
                    if economics.get("status") == "PROVEN":
                        last_proven_frozen_replacements[key] = (
                            replacement_receipt
                        )
            if current is None:
                continue
            counts["selected_events"] += 1
            old = previous.get(key)
            if isinstance(old, Mapping):
                marked = exit_mark(
                    old,
                    event,
                    decision_at=decision_at,
                    fee_rate=float(config.get("fee_rate") or 0.0),
                    maximum_quote_age_seconds=float(
                        config.get("maximum_quote_age_seconds") or 300.0
                    ),
                )
                latest_exit[key] = {
                    "station_date": key,
                    "observed_at_utc": selected_at,
                    "token_id": old.get("token_id"),
                    "bucket_label": old.get("bucket_label"),
                    **marked,
                }
                if marked.get("status") == "PROVEN":
                    counts["proven_full_exits"] += 1
                if marked.get("missing_bid"):
                    counts["missing_bids"] += 1
                if (marked.get("freshness") or {}).get("status") == "stale_quote":
                    counts["stale_quotes"] += 1
                if str(old.get("token_id")) == str(current.get("token_id")):
                    counts["same_selection_marks"] += 1
                else:
                    counts["selection_transitions"] += 1
                    economics = replacement_mark(
                        old,
                        current,
                        event,
                        decision_at=decision_at,
                        stake_usd=float(config.get("stake_usd") or 1.0),
                        fee_rate=float(config.get("fee_rate") or 0.0),
                        maximum_quote_age_seconds=float(
                            config.get("maximum_quote_age_seconds") or 300.0
                        ),
                    )
                    if economics.get("status") == "PROVEN":
                        counts["proven_replacements"] += 1
                    receipt = {
                        "station_date": key,
                        "observed_at_utc": selected_at,
                        "capture_generation_id": event.get(
                            "capture_generation_id"
                        ),
                        "old_selection": old,
                        "new_selection": current,
                        "replacement_economics": economics,
                        "decision_influence": False,
                    }
                    receipt["receipt_id"] = hashlib.sha256(
                        canonical(receipt).encode("utf-8")
                    ).hexdigest()
                    transitions.append(receipt)
            previous[key] = current

    receipt_limit = max(int(config.get("transition_receipt_limit") or 2000), 1)
    if len(transitions) > receipt_limit:
        transitions = transitions[-receipt_limit:]

    integrity_status = "BROKEN" if counts["integrity_errors"] else "PROVEN"
    evidence_status = (
        "BROKEN"
        if integrity_status == "BROKEN"
        else "PROVEN" if counts["proven_replacements"] else "NO_EVIDENCE"
    )
    state.update({
        "schema_version": "v12_replacement_economics_observer_state_v3",
        "epoch_id": config.get("epoch_id"),
        "frozen_at_utc": config.get("frozen_at_utc"),
        "offsets": offsets,
        "file_identities": identities,
        "previous_selection_by_station_date": previous,
        "latest_exit_by_station_date": latest_exit,
        "frozen_first_selection_by_station_date": frozen_entries,
        "latest_frozen_first_selection_exit_by_station_date": frozen_exits,
        "latest_frozen_first_selection_replacement_by_station_date": (
            frozen_replacements
        ),
        "last_proven_frozen_first_selection_exit_by_station_date": (
            last_proven_frozen_exits
        ),
        "last_proven_frozen_first_selection_replacement_by_station_date": (
            last_proven_frozen_replacements
        ),
        "selection_transitions": transitions,
        "transition_receipt_limit": receipt_limit,
        "counts": counts,
        "first_selection_integrity_errors": sorted(persisted_first_errors),
        # Keep the human-facing status honest: a healthy observer without a
        # complete executable transition is still NO_EVIDENCE, not PROVEN.
        "status": evidence_status,
        "integrity_status": integrity_status,
        "evidence_status": evidence_status,
        "safety": SAFETY,
    })
    retain_post_selection_source_conflicts(state, city_health)
    if migrated_from is not None:
        state["migrated_from"] = migrated_from
    return state


def retain_post_selection_source_conflicts(
    state: dict[str, Any], city_health: Mapping[str, Any] | None
) -> None:
    """Append changed conflict evidence; never erase resolved observations."""

    receipts = list(state.get("post_selection_source_conflict_receipts") or [])
    latest = dict(
        state.get("latest_post_selection_source_conflict_by_station_date") or {}
    )
    entries = state.get("frozen_first_selection_by_station_date") or {}
    exits = state.get("latest_frozen_first_selection_exit_by_station_date") or {}
    replacements = (
        state.get("latest_frozen_first_selection_replacement_by_station_date")
        or {}
    )
    proven_exits = (
        state.get("last_proven_frozen_first_selection_exit_by_station_date")
        or {}
    )
    proven_replacements = (
        state.get(
            "last_proven_frozen_first_selection_replacement_by_station_date"
        ) or {}
    )
    generated_text = (city_health or {}).get("generated_at_utc")
    generated = parse_time(generated_text)
    for health in (city_health or {}).get("events") or []:
        if not isinstance(health, Mapping):
            continue
        source = health.get("source_contract") or {}
        if not source.get("source_conflicts"):
            continue
        key = f"{str(health.get('station') or '').upper()}|{health.get('local_date')}"
        entry = entries.get(key)
        if not isinstance(entry, Mapping):
            continue
        selected = parse_time(entry.get("selected_at_utc"))
        conflict_after_entry = (
            selected is not None and generated is not None and selected < generated
        )
        actual = source.get("actual") or {}
        receipt = {
            "station_date": key,
            "health_generated_at_utc": generated_text,
            "status": "PROVEN" if conflict_after_entry else "NO_EVIDENCE",
            "reason": (
                "later_health_snapshot_contains_source_conflict_after_frozen_first_selection"
                if conflict_after_entry
                else "conflict_and_entry_order_not_proven"
            ),
            "first_selection": dict(entry),
            "source_conflict": {
                "status": source.get("status"),
                "reason": source.get("reason"),
                "conflicts": source.get("source_conflicts") or [],
                "operational_running_daily_max_c": actual.get(
                    "operational_running_daily_max_c"
                ),
                "official_history_running_daily_max_c": actual.get(
                    "official_history_running_daily_max_c"
                ),
                "running_max_delta_c": actual.get("running_max_delta_c"),
            },
            "frozen_entry_exit": exits.get(key) or {
                "status": "NO_EVIDENCE",
                "reason": "no_post_selection_quote_observed_yet",
            },
            "frozen_entry_replacement": replacements.get(key) or {
                "status": "NO_EVIDENCE",
                "reason": "no_post_selection_replacement_observed_yet",
            },
            "last_proven_frozen_entry_exit": proven_exits.get(key),
            "last_proven_frozen_entry_replacement": proven_replacements.get(
                key
            ),
            "all_observations_retained": True,
            "decision_influence": False,
        }
        receipt["receipt_id"] = hashlib.sha256(
            canonical(receipt).encode("utf-8")
        ).hexdigest()
        if (latest.get(key) or {}).get("receipt_id") == receipt["receipt_id"]:
            continue
        latest[key] = receipt
        receipts.append(receipt)
    limit = max(int(state.get("transition_receipt_limit") or 2000), 1)
    if len(receipts) > limit:
        receipts = receipts[-limit:]
    state["post_selection_source_conflict_receipts"] = receipts
    state["latest_post_selection_source_conflict_by_station_date"] = latest


def post_selection_source_conflicts(
    state: Mapping[str, Any], city_health: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    entries = state.get("frozen_first_selection_by_station_date") or {}
    exits = state.get("latest_frozen_first_selection_exit_by_station_date") or {}
    replacements = (
        state.get("latest_frozen_first_selection_replacement_by_station_date")
        or {}
    )
    proven_exits = (
        state.get("last_proven_frozen_first_selection_exit_by_station_date")
        or {}
    )
    proven_replacements = (
        state.get(
            "last_proven_frozen_first_selection_replacement_by_station_date"
        ) or {}
    )
    generated = parse_time((city_health or {}).get("generated_at_utc"))
    rows: list[dict[str, Any]] = []
    for health in (city_health or {}).get("events") or []:
        if not isinstance(health, Mapping):
            continue
        source = health.get("source_contract") or {}
        if not source.get("source_conflicts"):
            continue
        key = f"{str(health.get('station') or '').upper()}|{health.get('local_date')}"
        entry = entries.get(key)
        if not isinstance(entry, Mapping):
            continue
        selected = parse_time(entry.get("selected_at_utc"))
        actual = source.get("actual") or {}
        conflict_after_entry = (
            selected is not None and generated is not None and selected < generated
        )
        rows.append({
            "station_date": key,
            "status": "PROVEN" if conflict_after_entry else "NO_EVIDENCE",
            "reason": (
                "later_health_snapshot_contains_source_conflict_after_frozen_first_selection"
                if conflict_after_entry
                else "conflict_and_entry_order_not_proven"
            ),
            "first_selection_preceded_current_conflict": conflict_after_entry,
            "first_selection": dict(entry),
            "current_source_conflict": {
                "health_generated_at_utc": (city_health or {}).get(
                    "generated_at_utc"
                ),
                "status": source.get("status"),
                "reason": source.get("reason"),
                "conflicts": source.get("source_conflicts") or [],
                "operational_running_daily_max_c": actual.get(
                    "operational_running_daily_max_c"
                ),
                "official_history_running_daily_max_c": actual.get(
                    "official_history_running_daily_max_c"
                ),
                "running_max_delta_c": actual.get("running_max_delta_c"),
            },
            "latest_frozen_entry_exit": exits.get(key) or {
                "status": "NO_EVIDENCE",
                "reason": "no_post_selection_quote_observed_yet",
            },
            "latest_frozen_entry_replacement": replacements.get(key) or {
                "status": "NO_EVIDENCE",
                "reason": "no_post_selection_replacement_observed_yet",
            },
            "last_proven_frozen_entry_exit": proven_exits.get(key),
            "last_proven_frozen_entry_replacement": proven_replacements.get(
                key
            ),
            "all_observations_retained": True,
            "decision_influence": False,
        })
    return sorted(rows, key=lambda row: row["station_date"])


def report(
    state: Mapping[str, Any], city_health: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    counts = dict(state.get("counts") or {})
    conflicts = post_selection_source_conflicts(state, city_health)
    return {
        "schema_version": "v12_replacement_economics_observer_v3",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "epoch_id": state.get("epoch_id"),
        "frozen_at_utc": state.get("frozen_at_utc"),
        "status": state.get("status"),
        "integrity_status": state.get("integrity_status"),
        "evidence_status": state.get("evidence_status"),
        "summary": counts,
        "latest_exit_by_station_date": state.get(
            "latest_exit_by_station_date"
        ) or {},
        "latest_frozen_first_selection_exit_by_station_date": state.get(
            "latest_frozen_first_selection_exit_by_station_date"
        ) or {},
        "latest_frozen_first_selection_replacement_by_station_date": state.get(
            "latest_frozen_first_selection_replacement_by_station_date"
        ) or {},
        "last_proven_frozen_first_selection_exit_by_station_date": state.get(
            "last_proven_frozen_first_selection_exit_by_station_date"
        ) or {},
        "last_proven_frozen_first_selection_replacement_by_station_date": state.get(
            "last_proven_frozen_first_selection_replacement_by_station_date"
        ) or {},
        "post_selection_source_conflicts": conflicts,
        "post_selection_source_conflict_receipts": state.get(
            "post_selection_source_conflict_receipts"
        ) or [],
        "post_selection_source_conflict_summary": {
            "cases": len(conflicts),
            "proven_frozen_exits": sum(
                (row.get("latest_frozen_entry_exit") or {}).get("status")
                == "PROVEN"
                for row in conflicts
            ),
            "no_evidence_frozen_exits": sum(
                (row.get("latest_frozen_entry_exit") or {}).get("status")
                != "PROVEN"
                for row in conflicts
            ),
            "proven_frozen_replacements": sum(
                ((row.get("latest_frozen_entry_replacement") or {}).get(
                    "replacement_economics"
                ) or {}).get("status") == "PROVEN"
                for row in conflicts
            ),
        },
        "selection_transitions": state.get("selection_transitions") or [],
        "transition_receipt_limit": state.get("transition_receipt_limit"),
        "source_observations_retained_in_v12_journal": True,
        "journal_event_field": "selection_events",
        "safety": SAFETY,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--journal-dir", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--forward-score", type=Path)
    parser.add_argument("--city-health", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    state = (
        json.loads(args.state.read_text(encoding="utf-8"))
        if args.state.exists() else {}
    )
    forward_score = (
        json.loads(args.forward_score.read_text(encoding="utf-8"))
        if args.forward_score and args.forward_score.exists()
        else {}
    )
    city_health = (
        json.loads(args.city_health.read_text(encoding="utf-8"))
        if args.city_health and args.city_health.exists()
        else {}
    )
    first_selections, first_selection_errors = frozen_first_selection_inputs(
        forward_score
    )
    state = observe(
        config=config,
        journal_dir=args.journal_dir,
        state=state,
        first_selections=first_selections,
        first_selection_integrity_errors=first_selection_errors,
        city_health=city_health,
    )
    atomic_json(args.state, state)
    payload = report(state, city_health)
    atomic_json(args.output, payload)
    print(canonical({
        "status": payload["status"],
        "evidence_status": payload["evidence_status"],
        "summary": payload["summary"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
