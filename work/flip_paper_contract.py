#!/usr/bin/env python3
"""Paper-only contract for adjacent temperature-bucket flips.

The module deliberately does not decide whether a weather idea is good enough.
It records every market-leader transition, proves it with two distinct
consecutive snapshots, and keeps execution evidence separate from the signal.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


STAGES = {"possible", "confirmed", "late", "false"}
ACTIVE_STATUSES = {"open", "official_pending"}
EXIT_LANES = {
    "quick": 0.0,
    "profit_25": 0.25,
    "profit_75": 0.75,
}
POSITION_TIMELINE_LIMIT = 256
EVENT_HISTORY_LIMIT = 5000
PAPER_CONTRACT_VERSION = "flip-paper-contract-v2.2"
DECISION_PASSPORT_VERSION = "paper-decision-passport-v1"
CLOSED_POSITION_EXECUTION_LIMIT = 6
OPEN_POSITION_EXECUTION_LIMIT = 24
CLOSED_COMPARISON_EXECUTION_LIMIT = 4
OPEN_COMPARISON_EXECUTION_LIMIT = 8
CLOSED_POSITION_MANAGEMENT_LIMIT = 24
OPEN_POSITION_MANAGEMENT_LIMIT = 64
BOOK_LEVEL_HISTORY_LIMIT = 8
EXECUTION_TIMELINE_LEVEL_LIMIT = 2
EVENT_COUNT_KEYS = (
    "possible", "confirmed", "late", "false", "up", "down",
    "weather_backed_events", "weather_missing_or_date_misaligned_events",
    "future_weather_snapshot_rejected",
)
WEATHER_FACT_KEYS = (
    "captured_with_book", "date_aligned", "fresh", "causal_snapshot_status",
    "weather_snapshot_utc", "observation_age_minutes", "verification_ready",
    "current_temp_c", "current_temp_market_unit", "observed_max_c",
    "observed_max_market_unit", "observed_max_time_local", "remaining_gain_c",
    "day_state", "temperature_phase", "time_of_day_phase",
    "cloud_cover_category", "dewpoint_c", "wind_speed_knots", "wind_gust_knots",
    "phenomena", "source", "source_quality_grade", "source_conflict_flags",
    "source_consistency_score", "observation_trust_score",
    "source_state_date", "decision_influence", "rejection_reasons",
    "rejected_observation",
)


def number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def compact_weather_facts(value: Any) -> dict[str, Any]:
    """Keep only facts needed to audit a flip; never embed model trajectories."""
    if not isinstance(value, dict):
        return {}
    compact = {key: deepcopy(value[key]) for key in WEATHER_FACT_KEYS if key in value}
    return compact


def compact_state_weather(state: dict[str, Any]) -> None:
    """Migrate previously oversized in-memory records without losing audit facts."""
    def visit(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if "weather_facts" in value:
                value["weather_facts"] = compact_weather_facts(value["weather_facts"])
            for key, item in list(value.items()):
                if key != "weather_facts":
                    visit(item)
    visit(state)


def compact_position_history(state: dict[str, Any]) -> int:
    """Bound historical book copies without removing trade evidence.

    Entry evidence, every selected exit and official settlement live in their
    own fields.  Keeping hundreds of intermediate full order books for a
    closed paper position only makes the observer exceed its VPS memory cap.
    """
    compacted = 0
    for position in [
        *(state.get("positions") or []),
        *(state.get("comparison_positions") or []),
    ]:
        status = str(position.get("status") or "")
        comparison = bool(position.get("non_portfolio_comparison"))
        if comparison:
            execution_limit = (
                OPEN_COMPARISON_EXECUTION_LIMIT
                if status == "open" else CLOSED_COMPARISON_EXECUTION_LIMIT
            )
        else:
            execution_limit = (
                OPEN_POSITION_EXECUTION_LIMIT
                if status == "open" else CLOSED_POSITION_EXECUTION_LIMIT
            )
        management_limit = (
            OPEN_POSITION_MANAGEMENT_LIMIT
            if status == "open" else CLOSED_POSITION_MANAGEMENT_LIMIT
        )
        for key, limit in (
            ("execution_timeline", execution_limit),
            ("management_timeline", management_limit),
        ):
            timeline = position.get(key)
            if not isinstance(timeline, list) or len(timeline) <= limit:
                continue
            archived = len(timeline) - limit
            del timeline[:-limit]
            history = position.setdefault("history_compaction", {})
            history[key] = int(history.get(key) or 0) + archived
            compacted += archived
        for snapshot in position.get("execution_timeline") or []:
            if not isinstance(snapshot, dict):
                continue
            for key in ("bids", "asks"):
                levels = snapshot.get(key)
                if isinstance(levels, list) and len(levels) > EXECUTION_TIMELINE_LEVEL_LIMIT:
                    compacted += len(levels) - EXECUTION_TIMELINE_LEVEL_LIMIT
                    snapshot[key] = levels[:EXECUTION_TIMELINE_LEVEL_LIMIT]
        position["history_contract"] = {
            "entry": "entry and decision_passport retained in full",
            "selected_exits": "each exit lane and official hold retained in full",
            "closed_execution_tail": CLOSED_POSITION_EXECUTION_LIMIT,
            "open_execution_tail": OPEN_POSITION_EXECUTION_LIMIT,
            "comparison_execution_tail": OPEN_COMPARISON_EXECUTION_LIMIT,
            "execution_quote_levels": EXECUTION_TIMELINE_LEVEL_LIMIT,
        }
    return compacted


def compact_active_comparison_position(position: dict[str, Any]) -> dict[str, Any]:
    """Return the complete operational card for one open alternative.

    Full pre-compaction evidence is kept in the migration backup/archive. The
    hot card retains every field used for quote management and settlement, but
    not repeated historical payloads which are irrelevant to future updates.
    """
    scalar_keys = (
        "position_id", "event_key", "city", "settlement_station",
        "settlement_station_provenance", "settlement_station_backfilled_at_utc",
        "market_date", "bucket", "token_id", "direction", "captured_at_utc",
        "requested_stake_usd", "paper_only", "weather_evidence_status",
        "paper_size_usd", "comparison_notional_usd", "allocation", "status",
        "blocked_by_position_id", "non_portfolio_comparison", "last_mark_at_utc",
        "accounting_status", "paper_contract_version",
    )
    card = {
        key: deepcopy(position[key])
        for key in scalar_keys
        if key in position
    }
    card["weather_evidence_warnings"] = list(
        position.get("weather_evidence_warnings") or []
    )
    card["weather_facts"] = compact_weather_facts(position.get("weather_facts"))
    entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
    book = entry.get("book_evidence") if isinstance(entry.get("book_evidence"), dict) else {}
    card["entry"] = {
        key: deepcopy(value)
        for key, value in entry.items()
        if key != "book_evidence"
    }
    card["entry"]["book_evidence"] = {
        key: deepcopy(value[:EXECUTION_TIMELINE_LEVEL_LIMIT])
        if key in {"bids", "asks", "bids_top", "asks_top"}
        and isinstance(value, list)
        else deepcopy(value)
        for key, value in book.items()
        if key not in {"weather_facts", "management_signal", "ladder"}
    }
    card["exit_lanes"] = deepcopy(position.get("exit_lanes") or {})
    card["hold"] = deepcopy(position.get("hold") or {
        "name": "hold",
        "status": "official_pending",
        "official_settlement_only": True,
    })
    warnings = card["hold"].get("forecast_warnings_ignored")
    if isinstance(warnings, list) and len(warnings) > 8:
        card["hold"]["forecast_warnings_ignored"] = warnings[-8:]
    for key, limit in (
        ("execution_timeline", OPEN_COMPARISON_EXECUTION_LIMIT),
        ("management_timeline", 8),
        ("physical_reference_rejections", 8),
    ):
        timeline = position.get(key)
        card[key] = deepcopy(timeline[-limit:]) if isinstance(timeline, list) else []
    for key in ("physical_confirmation", "latest_executable_quote"):
        if key in position:
            card[key] = deepcopy(position[key])
    card["runtime_compaction_contract"] = {
        "full_pre_compaction_evidence": (
            "flip_paper_comparison_archive/active_evidence/*.jsonl"
        ),
        "hot_state": "fields required for future quotes and official settlement",
    }
    return card


def compact_money_position(position: dict[str, Any]) -> dict[str, Any]:
    """Keep the complete accounting/passport card without repeated books."""
    card = compact_active_comparison_position(position)
    status = str(position.get("status") or "")
    execution_limit = (
        OPEN_POSITION_EXECUTION_LIMIT
        if status == "open" else CLOSED_POSITION_EXECUTION_LIMIT
    )
    management_limit = (
        OPEN_POSITION_MANAGEMENT_LIMIT
        if status == "open" else CLOSED_POSITION_MANAGEMENT_LIMIT
    )
    for key, limit in (
        ("execution_timeline", execution_limit),
        ("management_timeline", management_limit),
    ):
        timeline = position.get(key)
        card[key] = deepcopy(timeline[-limit:]) if isinstance(timeline, list) else []
    for key in (
        "closed_at_utc", "close_reason", "official_winner_bucket",
        "official_token_payout", "official_payout_usd", "realized_pnl_usd",
        "replacement_exit", "replaced_by_position_id", "replaced_by_event_key",
        "replaces_position_id", "replacement_entry_after_exit",
        "settlement_station_provenance", "history_compaction",
    ):
        if key in position:
            card[key] = deepcopy(position[key])
    passport = position.get("decision_passport")
    card["decision_passport"] = (
        deepcopy(passport) if isinstance(passport, dict) else passport
    )
    card["runtime_compaction_contract"] = {
        "full_pre_compaction_evidence": (
            "flip_paper_position_evidence_archive/*.jsonl"
        ),
        "hot_state": (
            "official accounting, immutable decision passport, selected exits, "
            "and fields required for future quotes/settlement"
        ),
    }
    return card


def compact_money_positions(state: dict[str, Any]) -> int:
    compacted: list[dict[str, Any]] = []
    changed = 0
    for position in state.get("positions") or []:
        if not isinstance(position, dict):
            continue
        card = compact_money_position(position)
        changed += int(card != position)
        compacted.append(card)
    state["positions"] = compacted
    return changed


def compact_active_comparison_positions(state: dict[str, Any]) -> int:
    positions = state.get("comparison_positions") or []
    compacted: list[dict[str, Any]] = []
    changed = 0
    for position in positions:
        if not isinstance(position, dict):
            continue
        if str(position.get("status") or "") in ACTIVE_STATUSES:
            card = compact_active_comparison_position(position)
            changed += int(card != position)
            compacted.append(card)
        else:
            compacted.append(position)
    state["comparison_positions"] = compacted
    return changed


def compact_historical_order_books(state: dict[str, Any]) -> int:
    """Keep enough visible levels to audit a fill, not the whole raw archive.

    Aggregate depth, executed average price and the original JSONL book archive
    remain available.  Keeping every historical level in every comparison is
    redundant and can make a 1 GB observer unable to start.
    """
    trimmed = 0
    book_keys = {"bids", "asks", "bids_top", "asks_top"}

    def visit(value: Any) -> None:
        nonlocal trimmed
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        for key, item in list(value.items()):
            if key in book_keys and isinstance(item, list):
                if len(item) > BOOK_LEVEL_HISTORY_LIMIT:
                    trimmed += len(item) - BOOK_LEVEL_HISTORY_LIMIT
                    value[key] = item[:BOOK_LEVEL_HISTORY_LIMIT]
                continue
            visit(item)

    visit(state)
    return trimmed


def compact_event_history(
    state: dict[str, Any],
    limit: int = EVENT_HISTORY_LIMIT,
) -> int:
    """Bound runtime memory while the append-only JSONL keeps the full history."""
    events = state.get("events")
    if not isinstance(events, list) or len(events) <= max(0, limit):
        return 0
    keep = max(0, limit)
    archived = events[:-keep] if keep else events[:]
    totals = state.setdefault("event_archive_totals", {})
    totals["rows"] = int(totals.get("rows") or 0) + len(archived)
    for stage in ("possible", "confirmed", "late", "false"):
        totals[stage] = int(totals.get(stage) or 0) + sum(
            row.get("stage") == stage for row in archived if isinstance(row, dict)
        )
    for direction in ("up", "down"):
        totals[direction] = int(totals.get(direction) or 0) + sum(
            row.get("direction") == direction
            for row in archived
            if isinstance(row, dict)
        )
    weather_backed = sum(
        (facts := row.get("weather_facts") or {}).get("date_aligned") is True
        and facts.get("fresh") is True
        for row in archived
        if isinstance(row, dict)
    )
    future_rejected = sum(
        (row.get("weather_facts") or {}).get("causal_snapshot_status")
        == "future_weather_snapshot"
        for row in archived
        if isinstance(row, dict)
    )
    totals["weather_backed_events"] = (
        int(totals.get("weather_backed_events") or 0) + weather_backed
    )
    totals["weather_missing_or_date_misaligned_events"] = (
        int(totals.get("weather_missing_or_date_misaligned_events") or 0)
        + len(archived) - weather_backed
    )
    totals["future_weather_snapshot_rejected"] = (
        int(totals.get("future_weather_snapshot_rejected") or 0)
        + future_rejected
    )
    state["events"] = events[-keep:] if keep else []
    state["event_history_contract"] = {
        "full_history": "flip_paper_journal.jsonl",
        "runtime_tail_limit": keep,
        "archived_rows": int(totals.get("rows") or 0),
    }
    return len(archived)


def archive_inactive_comparison_positions(
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Move finished alternative positions out of the hot runtime state.

    The returned rows must be written to the append-only archive before the
    compact state is committed. Open alternatives remain available for quote
    updates and official settlement. Aggregate counters keep reports stable.
    """
    retained: list[dict[str, Any]] = []
    archived_rows: list[dict[str, Any]] = []
    for position in state.get("comparison_positions") or []:
        if not isinstance(position, dict):
            continue
        if str(position.get("status") or "") in ACTIVE_STATUSES:
            retained.append(position)
        else:
            archived_rows.append(position)
    if not archived_rows:
        state["comparison_positions"] = retained
        return []

    totals = state.setdefault("comparison_archive_totals", {})
    totals["rows"] = int(totals.get("rows") or 0) + len(archived_rows)
    status_counts = totals.setdefault("status_counts", {})
    for position in archived_rows:
        status = str(position.get("status") or "unknown")
        status_counts[status] = int(status_counts.get(status) or 0) + 1
    officially_closed = [
        row for row in archived_rows
        if row.get("status") == "closed_official"
    ]
    totals["officially_closed"] = (
        int(totals.get("officially_closed") or 0) + len(officially_closed)
    )
    totals["official_hold_pnl_usd"] = round(
        (number(totals.get("official_hold_pnl_usd")) or 0.0)
        + sum(
            number((row.get("hold") or {}).get("pnl_usd")) or 0.0
            for row in officially_closed
        ),
        8,
    )
    state["comparison_positions"] = retained
    state["comparison_history_contract"] = {
        "runtime": "active alternatives only",
        "archive": "flip_paper_comparison_archive/*.jsonl",
        "policy": "all finished alternatives archived; no observation discarded",
    }
    return archived_rows


def add_money_archive_totals(
    totals: dict[str, Any], positions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Accumulate immutable accounting facts for cold money positions."""
    totals = deepcopy(totals or {})
    totals["rows"] = int(totals.get("rows") or 0) + len(positions)
    status_counts = dict(totals.get("status_counts") or {})
    replacements = 0
    replacement_pnl = 0.0
    official = 0
    official_with_pnl = 0
    official_pnl = 0.0
    largest_winner = number(totals.get("largest_official_winner_usd")) or 0.0
    for position in positions:
        status = str(position.get("status") or "unknown")
        status_counts[status] = int(status_counts.get(status) or 0) + 1
        if status == "closed_replaced":
            replacements += 1
            replacement_pnl += number(position.get("realized_pnl_usd")) or 0.0
        if status == "closed_official":
            official += 1
            pnl = number(position.get("realized_pnl_usd"))
            if pnl is not None:
                official_with_pnl += 1
                official_pnl += pnl
                largest_winner = max(largest_winner, pnl)
    totals["status_counts"] = status_counts
    totals["completed_replacements"] = (
        int(totals.get("completed_replacements") or 0) + replacements
    )
    totals["replacement_realized_pnl_usd"] = round(
        (number(totals.get("replacement_realized_pnl_usd")) or 0.0)
        + replacement_pnl,
        8,
    )
    totals["officially_closed"] = (
        int(totals.get("officially_closed") or 0) + official
    )
    totals["officially_closed_with_pnl"] = (
        int(totals.get("officially_closed_with_pnl") or 0)
        + official_with_pnl
    )
    totals["official_realized_pnl_usd"] = round(
        (number(totals.get("official_realized_pnl_usd")) or 0.0)
        + official_pnl,
        8,
    )
    totals["largest_official_winner_usd"] = round(largest_winner, 8)
    return totals


def archive_inactive_money_positions(
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Move immutable money cards out of RAM without changing accounting."""
    retained: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []
    for position in state.get("positions") or []:
        if not isinstance(position, dict):
            continue
        if str(position.get("status") or "") in ACTIVE_STATUSES:
            retained.append(position)
        else:
            archived.append(position)
    state["positions"] = retained
    if archived:
        state["money_archive_totals"] = add_money_archive_totals(
            state.get("money_archive_totals") or {}, archived
        )
    state["money_history_contract"] = {
        "runtime": "active money positions only",
        "archive": "flip_paper_money_archive/*.jsonl",
        "learning_export": "FLIP_PAPER_LEARNING_POSITIONS.json",
        "policy": "all inactive money positions archived; no observation discarded",
    }
    return archived


def append_bounded_unique(
    container: dict[str, Any],
    key: str,
    item: dict[str, Any],
    limit: int = POSITION_TIMELINE_LIMIT,
) -> list[dict[str, Any]]:
    """Append one auditable record without allowing position state to grow forever."""
    timeline = container.get(key)
    if not isinstance(timeline, list):
        timeline = []
        container[key] = timeline
    if item not in timeline:
        timeline.append(item)
    if len(timeline) > limit:
        del timeline[:-limit]
    return timeline


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def empty_state() -> dict[str, Any]:
    return {
        "schema_version": "flip_paper_contract_state_v1",
        "leaders": {},
        "pending": {},
        "events": [],
        "active_exposures": {},
        "positions": [],
        "comparison_positions": [],
        "money_archive_totals": {
            "rows": 0,
            "status_counts": {},
            "completed_replacements": 0,
            "replacement_realized_pnl_usd": 0.0,
            "officially_closed": 0,
            "officially_closed_with_pnl": 0,
            "official_realized_pnl_usd": 0.0,
            "largest_official_winner_usd": 0.0,
        },
        "observations": [],
        "event_archive_totals": {
            "rows": 0,
            **{key: 0 for key in EVENT_COUNT_KEYS},
        },
    }


def market_key(snapshot: dict[str, Any]) -> str:
    city = str(snapshot.get("city") or "").strip()
    market_date = str(snapshot.get("market_date") or snapshot.get("date") or "").strip()
    if not city or not market_date:
        raise ValueError("city and market_date are required")
    return f"{city}|{market_date}"


def normalized_ladder(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    def levels(value: Any) -> list[dict[str, float]]:
        result = []
        for level in value if isinstance(value, list) else []:
            if not isinstance(level, dict):
                continue
            price, size = number(level.get("price")), number(level.get("size"))
            if price is not None and size is not None and 0 < price <= 1 and size > 0:
                result.append({"price": price, "size": size})
        return result

    clean: list[dict[str, Any]] = []
    for source in snapshot.get("ladder") or []:
        if not isinstance(source, dict):
            continue
        bucket = number(source.get("bucket"))
        probability = number(source.get("probability"))
        if bucket is None or probability is None:
            continue
        clean.append({
            "bucket": bucket,
            "probability": probability,
            "best_bid": (
                round(number(source.get("best_bid")), 8)
                if number(source.get("best_bid")) is not None else None
            ),
            "best_ask": (
                round(number(source.get("best_ask")), 8)
                if number(source.get("best_ask")) is not None else None
            ),
            "bid_depth": number(source.get("bid_depth")),
            "ask_depth": number(source.get("ask_depth")),
            "bids": levels(source.get("bids")),
            "asks": levels(source.get("asks")),
            "token_id": source.get("token_id"),
        })
    return clean


def leader(ladder: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not ladder:
        return None
    return max(ladder, key=lambda row: (row["probability"], -row["bucket"]))


def bucket_row(ladder: list[dict[str, Any]], bucket: float) -> dict[str, Any] | None:
    return next((row for row in ladder if row["bucket"] == bucket), None)


def adjacent_bucket_step(snapshot: dict[str, Any]) -> float:
    """Return the true neighbouring step of the market's temperature bins.

    Celsius contracts use one-degree bins.  The US contracts shown as
    98–99°F, 100–101°F, etc. advance by two numeric lower bounds, not one.
    Treating 98→100 as non-adjacent silently discarded real Fahrenheit flips;
    treating 100→90 as adjacent did the opposite.
    """
    return 2.0 if str(snapshot.get("market_unit") or "").upper() == "F" else 1.0


def is_adjacent_transition(
    snapshot: dict[str, Any],
    old_bucket: float,
    new_bucket: float,
) -> bool:
    return abs(abs(new_bucket - old_bucket) - adjacent_bucket_step(snapshot)) < 1e-9


def is_late(snapshot: dict[str, Any], new_row: dict[str, Any]) -> bool:
    explicit = snapshot.get("timing_late")
    if isinstance(explicit, bool):
        return explicit
    probability = number(new_row.get("probability")) or 0.0
    return bool(snapshot.get("physical_confirmed")) and probability >= 0.90


def execution_evidence(
    old_row: dict[str, Any] | None,
    new_row: dict[str, Any] | None,
) -> dict[str, Any]:
    old_bid = number((old_row or {}).get("best_bid"))
    old_depth = number((old_row or {}).get("bid_depth"))
    new_ask = number((new_row or {}).get("best_ask"))
    new_depth = number((new_row or {}).get("ask_depth"))
    return {
        "sell_old_bid": old_bid,
        "sell_old_depth_shares": old_depth,
        "buy_new_ask": new_ask,
        "buy_new_depth_shares": new_depth,
        "replacement_executable": bool(
            old_bid is not None and old_bid > 0
            and old_depth is not None and old_depth > 0
            and new_ask is not None and 0 < new_ask < 1
            and new_depth is not None and new_depth > 0
        ),
    }


def event_row(
    snapshot: dict[str, Any],
    old_bucket: float,
    new_bucket: float,
    stage: str,
    confirmations: int,
    old_row: dict[str, Any] | None,
    new_row: dict[str, Any] | None,
    reason: str | None = None,
) -> dict[str, Any]:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage}")
    captured = str(snapshot.get("captured_at_utc") or "")
    direction = "up" if new_bucket > old_bucket else "down"
    return {
        "event_key": (
            f"{market_key(snapshot)}|{old_bucket:g}>{new_bucket:g}|"
            f"{captured}|{stage}"
        ),
        "captured_at_utc": captured,
        "city": snapshot.get("city"),
        "station": snapshot.get("station"),
        "market_unit": str(snapshot.get("market_unit") or "C").upper(),
        "market_date": snapshot.get("market_date") or snapshot.get("date"),
        "old_leader_bucket": old_bucket,
        "new_neighbor_bucket": new_bucket,
        "bucket_distance": abs(new_bucket - old_bucket),
        "transition_kind": (
            "adjacent"
            if is_adjacent_transition(snapshot, old_bucket, new_bucket)
            else "non_adjacent"
        ),
        "direction": direction,
        "stage": stage,
        "consecutive_confirmations": confirmations,
        "weather_reason": snapshot.get("weather_reason"),
        "weather_facts": compact_weather_facts(snapshot.get("weather_facts")),
        "management_signal": deepcopy(
            snapshot.get("management_signal")
            if isinstance(snapshot.get("management_signal"), dict)
            else None
        ),
        "physical_confirmed": bool(snapshot.get("physical_confirmed")),
        "ladder_integrity": deepcopy(
            snapshot.get("ladder_integrity")
            if isinstance(snapshot.get("ladder_integrity"), dict)
            else None
        ),
        "diagnostic_reason": reason,
        "old_probability": number((old_row or {}).get("probability")),
        "new_probability": number((new_row or {}).get("probability")),
        "new_token_id": (new_row or {}).get("token_id"),
        "fee_rate": max(0.0, number(snapshot.get("fee_rate")) or 0.0),
        "fee_rate_source": snapshot.get("fee_rate_source"),
        "execution": execution_evidence(old_row, new_row),
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def decision_passport(event: dict[str, Any], fill: dict[str, Any]) -> dict[str, Any]:
    """Create the immutable, compact evidence record for one paper entry.

    This is intentionally descriptive: it never changes entry eligibility.
    It lets later reports distinguish a real missing fact from a bad decision.
    """
    unit = str(event.get("market_unit") or "C").upper()
    step = 2.0 if unit == "F" else 1.0
    selected = number(event.get("new_neighbor_bucket"))
    books = event.get("_ladder_books")
    nearby: list[dict[str, Any]] = []
    if isinstance(books, dict) and selected is not None:
        for bucket in (selected - step, selected, selected + step):
            row = books.get(bucket)
            if not isinstance(row, dict):
                continue
            nearby.append({
                "bucket": bucket,
                "best_bid": number(row.get("best_bid")),
                "best_ask": number(row.get("best_ask")),
                "bid_depth": number(row.get("bid_depth")),
                "ask_depth": number(row.get("ask_depth")),
                "probability": number(row.get("probability")),
                "token_id": row.get("token_id"),
            })
    return {
        "schema_version": DECISION_PASSPORT_VERSION,
        "paper_contract_version": PAPER_CONTRACT_VERSION,
        "captured_at_utc": event.get("captured_at_utc"),
        "city": event.get("city"),
        "market_date": event.get("market_date"),
        "settlement_station": event.get("station"),
        "market_unit": unit,
        "selected_bucket": selected,
        "selection_reason": "confirmed_adjacent_market_leader_transition",
        "event_key": event.get("event_key"),
        "transition": {
            "old_bucket": number(event.get("old_leader_bucket")),
            "new_bucket": selected,
            "kind": event.get("transition_kind"),
            "confirmations": event.get("consecutive_confirmations"),
        },
        "weather_facts": compact_weather_facts(event.get("weather_facts")),
        "entry_execution": {
            key: deepcopy(fill.get(key))
            for key in (
                "executable", "entry_price", "best_ask", "shares",
                "entry_cash_usd", "entry_fee_usd", "total_cost_usd",
                "fee_rate", "visible_shares", "fill_method",
            )
            if key in fill
        },
        "neighbouring_buckets": nearby,
        "ladder_integrity": deepcopy(event.get("ladder_integrity")),
        "decision_trace": deepcopy(event.get("decision_trace")),
        "paper_only": True,
    }


def _append_false_for_pending(
    state: dict[str, Any],
    snapshot: dict[str, Any],
    pending: dict[str, Any],
    ladder: list[dict[str, Any]],
    reason: str,
) -> None:
    state["events"].append(event_row(
        snapshot,
        pending["old_bucket"],
        pending["new_bucket"],
        "false",
        int(pending.get("confirmations") or 1),
        bucket_row(ladder, pending["old_bucket"]),
        bucket_row(ladder, pending["new_bucket"]),
        reason,
    ))


def observe_snapshot(state: dict[str, Any], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Record leader changes and return journal rows created by this snapshot."""
    key = market_key(snapshot)
    captured = parse_time(snapshot.get("captured_at_utc"))
    if captured is None:
        raise ValueError("valid captured_at_utc is required")
    ladder = normalized_ladder(snapshot)
    current = leader(ladder)
    if current is None:
        raise ValueError("ladder with probability values is required")

    before = len(state.setdefault("events", []))
    established = number(state.setdefault("leaders", {}).get(key))
    pending = state.setdefault("pending", {}).get(key)
    current_bucket = current["bucket"]
    if established is None:
        state["leaders"][key] = current_bucket
        return []

    if current_bucket == established:
        if pending:
            _append_false_for_pending(
                state, snapshot, pending, ladder, "leader_reverted_before_second_confirmation",
            )
            state["pending"].pop(key, None)
        return state["events"][before:]

    signature = f"{established:g}>{current_bucket:g}"
    captured_iso = captured.isoformat()
    if not pending or pending.get("signature") != signature:
        if pending:
            _append_false_for_pending(
                state, snapshot, pending, ladder, "different_transition_replaced_pending_transition",
            )
        stage = "late" if is_late(snapshot, current) else "possible"
        state["pending"][key] = {
            "signature": signature,
            "old_bucket": established,
            "new_bucket": current_bucket,
            "confirmations": 1,
            "last_confirmation_at_utc": captured_iso,
        }
        state["events"].append(event_row(
            snapshot, established, current_bucket, stage, 1,
            bucket_row(ladder, established), current,
            (
                "non_adjacent_transition_pending_confirmation"
                if not is_adjacent_transition(snapshot, established, current_bucket)
                else None
            ),
        ))
        return state["events"][before:]

    last_time = parse_time(pending.get("last_confirmation_at_utc"))
    if last_time is not None and captured <= last_time:
        return []

    pending["confirmations"] = int(pending.get("confirmations") or 1) + 1
    pending["last_confirmation_at_utc"] = captured_iso
    if pending["confirmations"] >= 2:
        stage = "late" if is_late(snapshot, current) else "confirmed"
        confirmed = event_row(
            snapshot, established, current_bucket, stage, pending["confirmations"],
            bucket_row(ladder, established), current,
            (
                "non_adjacent_transition_confirmed_leader_sync"
                if not is_adjacent_transition(snapshot, established, current_bucket)
                else None
            ),
        )
        # Kept only in state for sequential paper fill calculation. Reports
        # remain JSON-compatible and the internal key is removed afterwards.
        confirmed["_new_bucket_book"] = deepcopy(current)
        confirmed["_ladder_books"] = {
            row["bucket"]: deepcopy(row) for row in ladder
        }
        state["events"].append(confirmed)
        state["leaders"][key] = current_bucket
        state["pending"].pop(key, None)
        register_confirmed_flip(state, confirmed)
        confirmed.pop("_new_bucket_book", None)
        confirmed.pop("_ladder_books", None)
    return state["events"][before:]


def _entry_fill(event: dict[str, Any], stake_usd: float) -> dict[str, Any]:
    evidence = event.get("execution") or {}
    ask = number(evidence.get("buy_new_ask"))
    depth = number(evidence.get("buy_new_depth_shares"))
    if ask is None or not 0 < ask < 1 or depth is None or depth <= 0:
        return {"executable": False, "reason": "missing_executable_new_ask_or_depth"}
    new_bucket = event.get("_new_bucket_book")
    asks = (new_bucket or {}).get("asks") if isinstance(new_bucket, dict) else []
    if asks:
        remaining_cash = stake_usd
        shares = 0.0
        for level in sorted(asks, key=lambda item: number(item.get("price")) or 2.0):
            price, available = number(level.get("price")), number(level.get("size"))
            if price is None or available is None or price <= 0 or available <= 0:
                continue
            bought = min(available, remaining_cash / price)
            shares += bought
            remaining_cash -= bought * price
            if remaining_cash <= 1e-9:
                break
        if remaining_cash > 1e-9:
            return {
                "executable": False,
                "reason": "visible_ask_depth_too_small",
                "unfilled_cash_usd": round(remaining_cash, 8),
            }
        entry_cash = stake_usd - remaining_cash
        average_price = entry_cash / shares
        fee_rate = max(0.0, number(event.get("fee_rate")) or 0.0)
        entry_fee = entry_cash * fee_rate
        total_cost = entry_cash + entry_fee
        if shares <= total_cost + 1e-9:
            return {
                "executable": False,
                "reason": "negative_maximum_hold_pnl_after_entry_costs",
                "entry_price": round(average_price, 8),
                "shares": round(shares, 8),
                "entry_cash_usd": round(entry_cash, 8),
                "entry_fee_usd": round(entry_fee, 8),
                "total_cost_usd": round(total_cost, 8),
                "maximum_payout_usd": round(shares, 8),
                "fee_rate": fee_rate,
            }
        return {
            "executable": True,
            "entry_price": round(average_price, 8),
            "best_ask": ask,
            "shares": round(shares, 8),
            "entry_cash_usd": round(entry_cash, 8),
            "entry_fee_usd": round(entry_fee, 8),
            "total_cost_usd": round(total_cost, 8),
            "fee_rate": fee_rate,
            "visible_shares": depth,
            "fill_method": "sequential_visible_ask_levels",
            "book_evidence": deepcopy(new_bucket),
        }

    shares = stake_usd / ask
    if depth + 1e-9 < shares:
        return {
            "executable": False,
            "reason": "visible_ask_depth_too_small",
            "required_shares": round(shares, 8),
            "visible_shares": depth,
        }
    entry_cash = shares * ask
    fee_rate = max(0.0, number(event.get("fee_rate")) or 0.0)
    entry_fee = entry_cash * fee_rate
    total_cost = entry_cash + entry_fee
    if shares <= total_cost + 1e-9:
        return {
            "executable": False,
            "reason": "negative_maximum_hold_pnl_after_entry_costs",
            "entry_price": ask,
            "shares": round(shares, 8),
            "entry_cash_usd": round(entry_cash, 8),
            "entry_fee_usd": round(entry_fee, 8),
            "total_cost_usd": round(total_cost, 8),
            "maximum_payout_usd": round(shares, 8),
            "fee_rate": fee_rate,
        }
    return {
        "executable": True,
        "entry_price": ask,
        "shares": round(shares, 8),
        "entry_cash_usd": round(entry_cash, 8),
        "entry_fee_usd": round(entry_fee, 8),
        "total_cost_usd": round(total_cost, 8),
        "fee_rate": fee_rate,
        "visible_shares": depth,
        "fill_method": "top_ask_with_aggregate_share_depth_fallback",
        "book_evidence": deepcopy(new_bucket) if isinstance(new_bucket, dict) else {},
    }


def register_confirmed_flip(
    state: dict[str, Any],
    event: dict[str, Any],
    stake_usd: float = 1.0,
) -> dict[str, Any]:
    """Open or replace one active exposure using executable book evidence."""
    key = f"{event.get('city')}|{event.get('market_date')}"
    fill = _entry_fill(event, stake_usd)
    active_id = state.setdefault("active_exposures", {}).get(key)
    allocation = {
        "event_key": event.get("event_key"),
        "city": event.get("city"),
        "settlement_station": event.get("station"),
        "market_date": event.get("market_date"),
        "bucket": event.get("new_neighbor_bucket"),
        "token_id": event.get("new_token_id"),
        "direction": event.get("direction"),
        "captured_at_utc": event.get("captured_at_utc"),
        "requested_stake_usd": stake_usd,
        "weather_facts": compact_weather_facts(event.get("weather_facts")),
        "management_signal": deepcopy(event.get("management_signal")),
        "paper_only": True,
    }
    active_position = next(
        (
            position for position in state.get("positions") or []
            if position.get("position_id") == active_id
            and position.get("status") == "open"
        ),
        None,
    )
    weather_facts = event.get("weather_facts")
    weather_facts = weather_facts if isinstance(weather_facts, dict) else {}
    evidence_warnings: list[str] = []
    if event.get("transition_kind") != "adjacent":
        evidence_warnings.append("non_adjacent_market_transition")
    if weather_facts.get("date_aligned") is not True:
        evidence_warnings.append("weather_not_aligned_to_market_date")
    if weather_facts.get("fresh") is not True:
        evidence_warnings.append("weather_not_fresh_at_book_capture")
    causal_status = weather_facts.get("causal_snapshot_status")
    if causal_status not in (None, "causal_fresh"):
        evidence_warnings.append(str(causal_status))
    allocation["weather_evidence_status"] = (
        "causal_weather_confirmed" if not evidence_warnings
        else "paper_entry_with_evidence_warnings"
    )
    allocation["weather_evidence_warnings"] = evidence_warnings
    if active_id and active_position is None:
        allocation.update({
            "paper_size_usd": 0.0,
            "allocation": "observation_only",
            "reason": "active_exposure_state_inconsistent",
            "blocked_by_position_id": active_id,
        })
        state.setdefault("observations", []).append(allocation)
        return allocation
    if not fill.get("executable"):
        allocation.update({
            "paper_size_usd": 0.0,
            "allocation": "observation_only",
            "reason": fill.get("reason"),
            "execution": fill,
        })
        state.setdefault("observations", []).append(allocation)
        return allocation

    replacement_exit = None
    if active_position is not None:
        ladder_books = event.get("_ladder_books")
        if not isinstance(ladder_books, dict):
            ladder_books = {}
        active_book = ladder_books.get(number(active_position.get("bucket")))
        replacement_exit = executable_exit(
            active_position,
            active_book if isinstance(active_book, dict) else {},
            max(0.0, number(event.get("fee_rate")) or 0.0),
        )
        if not replacement_exit.get("executable"):
            comparison_id = f"{event.get('event_key')}|one-city-rule-comparison"
            comparison = next(
                (
                    row for row in state.setdefault("comparison_positions", [])
                    if row.get("position_id") == comparison_id
                ),
                None,
            )
            if comparison is None:
                comparison = {
                    **allocation,
                    "position_id": comparison_id,
                    "paper_size_usd": 0.0,
                    "comparison_notional_usd": stake_usd,
                    "allocation": "one_city_rule_counterfactual",
                    "status": "open",
                    "entry": deepcopy(fill),
                    "blocked_by_position_id": active_id,
                    "non_portfolio_comparison": True,
                    "exit_lanes": {
                        name: {
                            "name": name,
                            "target_return": target,
                            "status": "open",
                        }
                        for name, target in EXIT_LANES.items()
                    },
                    "hold": {
                        "name": "hold",
                        "status": "official_pending",
                        "official_settlement_only": True,
                    },
                    "management_timeline": [],
                    "execution_timeline": [],
                }
                comparison["exit_lanes"]["physical_confirmation"] = {
                    "name": "physical_confirmation",
                    "status": "open",
                    "requires_physical_confirmation": True,
                    "settlement_station": event.get("station"),
                    "requires_real_executable_bid": True,
                }
                state["comparison_positions"].append(comparison)
            allocation.update({
                "paper_size_usd": 0.0,
                "allocation": "observation_only",
                "reason": "active_position_exit_not_executable",
                "blocked_by_position_id": active_id,
                "replacement_exit": replacement_exit,
                "comparison_position_id": comparison_id,
                "comparison_contract": (
                    "separate $1 notional; does not change the one-active-"
                    "position portfolio"
                ),
            })
            state.setdefault("observations", []).append(allocation)
            return allocation

    position_id = f"{event.get('event_key')}|paper"
    position = {
        **allocation,
        "position_id": position_id,
        "paper_contract_version": PAPER_CONTRACT_VERSION,
        "decision_passport": decision_passport(event, fill),
        "accounting_status": "open",
        "paper_size_usd": stake_usd,
        "allocation": (
            "active_replacement" if active_position is not None
            else "active_exposure"
        ),
        "status": "open",
        "entry": fill,
        "exit_lanes": {
            name: {
                "name": name,
                "target_return": target,
                "status": "open" if name != "hold" else "official_pending",
            }
            for name, target in EXIT_LANES.items()
        },
        "hold": {
            "name": "hold",
            "status": "official_pending",
            "official_settlement_only": True,
        },
        "management_timeline": [],
        "execution_timeline": [],
    }
    position["exit_lanes"]["physical_confirmation"] = {
        "name": "physical_confirmation",
        "status": "open",
        "requires_physical_confirmation": True,
        "settlement_station": event.get("station"),
        "requires_real_executable_bid": True,
    }
    if active_position is not None and replacement_exit is not None:
        closed_at = event.get("captured_at_utc")
        active_position.update({
            "status": "closed_replaced",
            "closed_at_utc": closed_at,
            "close_reason": "confirmed_leader_transition",
            "replacement_exit": replacement_exit,
            "realized_pnl_usd": replacement_exit.get("pnl_usd"),
            "replaced_by_position_id": position_id,
            "replaced_by_event_key": event.get("event_key"),
        })
        hold = active_position.get("hold")
        if isinstance(hold, dict) and hold.get("status") == "official_pending":
            hold.update({
                "status": "closed_replaced",
                "closed_at_utc": closed_at,
                "pnl_usd": replacement_exit.get("pnl_usd"),
                "exit": deepcopy(replacement_exit),
            })
        position["replaces_position_id"] = active_position.get("position_id")
        position["replacement_entry_after_exit"] = True
    state.setdefault("positions", []).append(position)
    state["active_exposures"][key] = position_id
    return position


def demote_unprofitable_open_positions(state: dict[str, Any]) -> int:
    """Keep impossible entries visible as $0 observations, not money trades."""
    retained = []
    demoted = 0
    for position in state.get("positions") or []:
        entry = position.get("entry") or {}
        shares = number(entry.get("shares"))
        total_cost = number(entry.get("total_cost_usd"))
        if (
            position.get("status") == "open"
            and shares is not None
            and total_cost is not None
            and shares <= total_cost + 1e-9
        ):
            observation = deepcopy(position)
            observation.update({
                "paper_size_usd": 0.0,
                "allocation": "observation_only",
                "status": "not_opened",
                "reason": "negative_maximum_hold_pnl_after_entry_costs",
                "maximum_payout_usd": round(shares, 8),
            })
            state.setdefault("observations", []).append(observation)
            key = f"{position.get('city')}|{position.get('market_date')}"
            if (
                state.setdefault("active_exposures", {}).get(key)
                == position.get("position_id")
            ):
                state["active_exposures"].pop(key, None)
            demoted += 1
        else:
            retained.append(position)
    state["positions"] = retained
    return demoted


def executable_exit(position: dict[str, Any], book: dict[str, Any], fee_rate: float) -> dict[str, Any]:
    bid = number(book.get("best_bid"))
    depth = number(book.get("bid_depth"))
    shares = number((position.get("entry") or {}).get("shares")) or 0.0
    total_cost = (
        number((position.get("entry") or {}).get("total_cost_usd"))
        or number((position.get("entry") or {}).get("entry_cash_usd"))
        or 0.0
    )
    bids = book.get("bids") if isinstance(book.get("bids"), list) else []
    if bids:
        remaining = shares
        gross = 0.0
        for level in sorted(bids, key=lambda item: number(item.get("price")) or 0.0, reverse=True):
            price, available = number(level.get("price")), number(level.get("size"))
            if price is None or available is None or price <= 0 or available <= 0:
                continue
            sold = min(available, remaining)
            gross += sold * price
            remaining -= sold
            if remaining <= 1e-9:
                break
        if remaining > 1e-9:
            return {"executable": False, "reason": "visible_bid_depth_too_small"}
        exit_fee = gross * max(0.0, fee_rate)
        proceeds = gross - exit_fee
        pnl = proceeds - total_cost
        return {
            "executable": True,
            "bid": bid,
            "average_exit_price": round(gross / shares, 8) if shares else None,
            "depth_shares": depth,
            "gross_proceeds_usd": round(gross, 8),
            "exit_fee_usd": round(exit_fee, 8),
            "fee_rate": max(0.0, fee_rate),
            "proceeds_usd": round(proceeds, 8),
            "pnl_usd": round(pnl, 8),
            "return": round(pnl / total_cost, 8) if total_cost else None,
            "fill_method": "sequential_visible_bid_levels",
        }

    if bid is None or bid <= 0 or depth is None or depth + 1e-9 < shares:
        return {"executable": False}
    gross = shares * bid
    exit_fee = gross * max(0.0, fee_rate)
    proceeds = gross - exit_fee
    pnl = proceeds - total_cost
    return {
        "executable": True,
        "bid": bid,
        "depth_shares": depth,
        "gross_proceeds_usd": round(gross, 8),
        "exit_fee_usd": round(exit_fee, 8),
        "fee_rate": max(0.0, fee_rate),
        "proceeds_usd": round(proceeds, 8),
        "pnl_usd": round(pnl, 8),
        "return": round(pnl / total_cost, 8) if total_cost else None,
        "fill_method": "top_bid_with_aggregate_share_depth_fallback",
    }


def update_exit_comparisons(
    position: dict[str, Any],
    book: dict[str, Any],
    captured_at_utc: str,
    fee_rate: float = 0.0,
    *,
    physical_confirmation: dict[str, Any] | None = None,
    management_signal: dict[str, Any] | None = None,
    weather_facts: dict[str, Any] | None = None,
) -> None:
    """Update independent exit lanes without closing the common position."""
    quote = executable_exit(position, book, fee_rate)
    execution_snapshot = {
        "captured_at_utc": captured_at_utc,
        "best_bid": number(book.get("best_bid")),
        "best_ask": number(book.get("best_ask")),
        "bid_depth_shares": number(book.get("bid_depth")),
        "ask_depth_shares": number(book.get("ask_depth")),
        "bids": deepcopy(book.get("bids") or []),
        "asks": deepcopy(book.get("asks") or []),
        "fee_rate": max(0.0, fee_rate),
        "executable_exit": deepcopy(quote),
    }
    append_bounded_unique(position, "execution_timeline", execution_snapshot)

    if isinstance(management_signal, dict):
        signal = {
            "captured_at_utc": captured_at_utc,
            **deepcopy(management_signal),
            "weather_facts": compact_weather_facts(weather_facts),
        }
        append_bounded_unique(position, "management_timeline", signal)
        for lane in (position.get("exit_lanes") or {}).values():
            if not isinstance(lane, dict):
                continue
            lane["latest_fifth_layer_advisory"] = deepcopy(signal)
            lane["fifth_layer_policy"] = (
                "advisory_only_each_lane_decides_independently"
            )
        source = str(signal.get("source") or "").lower()
        reason = str(signal.get("reason") or signal.get("signal") or "").upper()
        if source == "forecast" or "MODEL_ZONE_INVALIDATED" in reason:
            hold = position.get("hold")
            if isinstance(hold, dict) and hold.get("status") == "official_pending":
                append_bounded_unique(hold, "forecast_warnings_ignored", signal)
                hold["policy"] = "forecast_warning_cannot_close_hold"

    if isinstance(physical_confirmation, dict):
        confirmation = {
            "captured_at_utc": captured_at_utc,
            **deepcopy(physical_confirmation),
            "weather_facts": compact_weather_facts(weather_facts),
        }
        invalid_physical_reference = bool(
            confirmation.get("settlement_station_match") is not True
            or confirmation.get("weather_date_aligned") is not True
            or confirmation.get("weather_fresh") is not True
        )
        if invalid_physical_reference:
            append_bounded_unique(
                position,
                "physical_reference_rejections",
                confirmation,
            )
        elif confirmation.get("confirmed") is True:
            position["physical_confirmation"] = confirmation

    for lane in (position.get("exit_lanes") or {}).values():
        if lane.get("status") != "open" or not quote.get("executable"):
            continue
        lane["latest_executable_quote"] = deepcopy(quote)
        result = number(quote.get("return"))
        target = number(lane.get("target_return"))
        if result is not None and target is not None and result > target - 1e-12:
            lane.update({
                "status": "closed_simulated",
                "closed_at_utc": captured_at_utc,
                "exit": deepcopy(quote),
            })
    physical_lane = (position.get("exit_lanes") or {}).get("physical_confirmation")
    confirmation = position.get("physical_confirmation")
    if (
        isinstance(physical_lane, dict)
        and physical_lane.get("status") == "open"
        and isinstance(confirmation, dict)
        and confirmation.get("confirmed") is True
        and quote.get("executable")
    ):
        physical_lane.update({
            "status": "closed_simulated",
            "closed_at_utc": captured_at_utc,
            "exit_reason": "settlement_station_physical_confirmation",
            "physical_confirmation": deepcopy(confirmation),
            "exit": deepcopy(quote),
        })
    # The shared position remains open for the hold comparison and for the
    # one-exposure invariant. Market exits above are counterfactual lanes.
    position["last_mark_at_utc"] = captured_at_utc
    position["latest_executable_quote"] = quote


def settle_position(
    state: dict[str, Any],
    position: dict[str, Any],
    winner_bucket: float,
    settled_at_utc: str,
) -> None:
    shares = number((position.get("entry") or {}).get("shares")) or 0.0
    total_cost = (
        number((position.get("entry") or {}).get("total_cost_usd"))
        or number((position.get("entry") or {}).get("entry_cash_usd"))
        or 0.0
    )
    payout = shares if number(position.get("bucket")) == number(winner_bucket) else 0.0
    position["hold"].update({
        "status": "closed_official",
        "closed_at_utc": settled_at_utc,
        "winner_bucket": winner_bucket,
        "payout_usd": round(payout, 8),
        "pnl_usd": round(payout - total_cost, 8),
    })
    position.update({
        "status": "closed_official",
        "closed_at_utc": settled_at_utc,
        "close_reason": "official_bucket_settlement",
        "official_winner_bucket": winner_bucket,
        "official_payout_usd": round(payout, 8),
        "realized_pnl_usd": round(payout - total_cost, 8),
        "accounting_status": "official_reconciled",
        "paper_contract_version": position.get("paper_contract_version")
        or PAPER_CONTRACT_VERSION,
    })
    key = f"{position.get('city')}|{position.get('market_date')}"
    if state.setdefault("active_exposures", {}).get(key) == position.get("position_id"):
        state["active_exposures"].pop(key, None)


def settle_position_token(
    state: dict[str, Any],
    position: dict[str, Any],
    token_payout: float,
    settled_at_utc: str,
    settlement_fee_rate: float = 0.0,
) -> None:
    """Settle the exact YES token without inferring a range/tail winner."""
    if token_payout not in {0.0, 1.0}:
        raise ValueError("official token payout must be 0 or 1")
    shares = number((position.get("entry") or {}).get("shares")) or 0.0
    total_cost = (
        number((position.get("entry") or {}).get("total_cost_usd"))
        or number((position.get("entry") or {}).get("entry_cash_usd"))
        or 0.0
    )
    gross_payout = shares * token_payout
    settlement_fee = gross_payout * max(0.0, settlement_fee_rate)
    net_payout = gross_payout - settlement_fee
    position["hold"].update({
        "status": "closed_official",
        "closed_at_utc": settled_at_utc,
        "token_id": position.get("token_id"),
        "official_token_payout": token_payout,
        "gross_payout_usd": round(gross_payout, 8),
        "settlement_fee_usd": round(settlement_fee, 8),
        "settlement_fee_rate": max(0.0, settlement_fee_rate),
        "payout_usd": round(net_payout, 8),
        "pnl_usd": round(net_payout - total_cost, 8),
        "settlement_evidence": "official_exact_token_payout",
    })
    position.update({
        "status": "closed_official",
        "closed_at_utc": settled_at_utc,
        "close_reason": "official_exact_token_payout",
        "official_token_payout": token_payout,
        "official_payout_usd": round(net_payout, 8),
        "realized_pnl_usd": round(net_payout - total_cost, 8),
        "accounting_status": "official_reconciled",
        "paper_contract_version": position.get("paper_contract_version")
        or PAPER_CONTRACT_VERSION,
    })
    key = f"{position.get('city')}|{position.get('market_date')}"
    if state.setdefault("active_exposures", {}).get(key) == position.get("position_id"):
        state["active_exposures"].pop(key, None)


def reconcile_legacy_official_positions(state: dict[str, Any]) -> int:
    """Repair the old export shape from the durable official hold result.

    The old runner correctly stored settlement PnL inside ``hold`` but left the
    top-level position blank.  This migration copies only already-calculated
    official values; it never invents prices, weather facts, or a model version.
    """
    repaired = 0
    for position in [
        *(state.get("positions") or []),
        *(state.get("comparison_positions") or []),
    ]:
        if position.get("status") != "closed_official":
            continue
        hold = position.get("hold")
        if not isinstance(hold, dict):
            position["accounting_status"] = "official_close_missing_hold_evidence"
            continue
        pnl = number(hold.get("pnl_usd"))
        payout = number(hold.get("payout_usd"))
        if pnl is None or payout is None:
            position["accounting_status"] = "official_close_missing_pnl_evidence"
            continue
        changed = False
        for key, value in {
            "realized_pnl_usd": round(pnl, 8),
            "official_payout_usd": round(payout, 8),
            "closed_at_utc": hold.get("closed_at_utc") or position.get("closed_at_utc"),
            "close_reason": position.get("close_reason") or "official_legacy_hold_reconciliation",
            "accounting_status": "official_reconciled_legacy",
            "paper_contract_version": position.get("paper_contract_version") or "legacy_unversioned",
        }.items():
            if position.get(key) != value:
                position[key] = value
                changed = True
        if position.get("decision_passport") is None:
            position["decision_passport"] = {
                "schema_version": "legacy_position_passport_v1",
                "paper_contract_version": "legacy_unversioned",
                "status": "not_captured_at_entry",
                "city": position.get("city"),
                "market_date": position.get("market_date"),
                "selected_bucket": position.get("bucket"),
                "settlement_station": position.get("settlement_station"),
                "weather_facts": compact_weather_facts(position.get("weather_facts")),
                "paper_only": True,
            }
            changed = True
        repaired += int(changed)
    return repaired


def _report_position_card(position: dict[str, Any]) -> dict[str, Any]:
    """Return a small, audit-friendly position view for the runtime report.

    The authoritative entry, execution and weather evidence stay in the state
    file and append-only journals.  Duplicating all of them in the report made
    a one-gigabyte observer decode the same order books twice.
    """
    entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
    passport = (
        position.get("decision_passport")
        if isinstance(position.get("decision_passport"), dict)
        else {}
    )
    return {
        "position_id": position.get("position_id"),
        "city": position.get("city"),
        "market_date": position.get("market_date"),
        "bucket": position.get("bucket"),
        "status": position.get("status"),
        "allocation": position.get("allocation"),
        "paper_contract_version": position.get("paper_contract_version"),
        "accounting_status": position.get("accounting_status"),
        "realized_pnl_usd": position.get("realized_pnl_usd"),
        "entry": {
            key: entry.get(key)
            for key in ("price", "avg_price", "total_cost_usd", "shares", "executable")
            if key in entry
        },
        "passport_status": passport.get("status"),
        "weather_summary": passport.get("weather_facts"),
    }


def report(
    state: dict[str, Any],
    *,
    include_records: bool = True,
) -> dict[str, Any]:
    events = state.get("events") or []
    archived = state.get("event_archive_totals") or {}
    positions = state.get("positions") or []
    comparison_positions = state.get("comparison_positions") or []
    comparison_archived = state.get("comparison_archive_totals") or {}
    money_archived = state.get("money_archive_totals") or {}
    observations = state.get("observations") or []
    replacements = [
        position
        for position in positions
        if position.get("status") == "closed_replaced"
    ]
    official_positions = [
        position for position in positions
        if position.get("status") == "closed_official"
    ]
    official_pnls = [
        number(position.get("realized_pnl_usd"))
        for position in official_positions
    ]
    reconciled_pnls = [pnl for pnl in official_pnls if pnl is not None]
    largest_winner = max(reconciled_pnls, default=0.0)
    weather_backed_count = sum(
        (facts := row.get("weather_facts") or {}).get("date_aligned") is True
        and facts.get("fresh") is True
        for row in events
    )
    payload = {
        "schema_version": "flip_paper_contract_report_v1",
        "paper_only": True,
        "summary": {
            "journal_rows": int(archived.get("rows") or 0) + len(events),
            "runtime_event_rows": len(events),
            "archived_event_rows": int(archived.get("rows") or 0),
            "possible": int(archived.get("possible") or 0)
            + sum(row.get("stage") == "possible" for row in events),
            "confirmed": int(archived.get("confirmed") or 0)
            + sum(row.get("stage") == "confirmed" for row in events),
            "late": int(archived.get("late") or 0)
            + sum(row.get("stage") == "late" for row in events),
            "false": int(archived.get("false") or 0)
            + sum(row.get("stage") == "false" for row in events),
            "up": int(archived.get("up") or 0)
            + sum(row.get("direction") == "up" for row in events),
            "down": int(archived.get("down") or 0)
            + sum(row.get("direction") == "down" for row in events),
            "money_positions": int(money_archived.get("rows") or 0) + len(positions),
            "runtime_money_positions": len(positions),
            "archived_money_positions": int(money_archived.get("rows") or 0),
            "one_city_rule_comparisons": (
                int(comparison_archived.get("rows") or 0)
                + len(comparison_positions)
            ),
            "one_city_rule_comparisons_officially_closed": (
                int(comparison_archived.get("officially_closed") or 0)
                + sum(
                row.get("status") == "closed_official"
                for row in comparison_positions
                )
            ),
            "one_city_rule_comparison_hold_pnl_usd": round(
                (number(comparison_archived.get("official_hold_pnl_usd")) or 0.0)
                + sum(
                    number((row.get("hold") or {}).get("pnl_usd")) or 0.0
                    for row in comparison_positions
                    if row.get("status") == "closed_official"
                ),
                8,
            ),
            "zero_dollar_observations": len(observations),
            "weather_backed_events": int(
                archived.get("weather_backed_events") or 0
            ) + weather_backed_count,
            "weather_missing_or_date_misaligned_events": int(
                archived.get("weather_missing_or_date_misaligned_events") or 0
            ) + len(events) - weather_backed_count,
            "future_weather_snapshot_rejected": int(
                archived.get("future_weather_snapshot_rejected") or 0
            ) + sum(
                (row.get("weather_facts") or {}).get("causal_snapshot_status")
                == "future_weather_snapshot"
                for row in events
            ),
            "active_exposures": len(state.get("active_exposures") or {}),
            "completed_replacements": (
                int(money_archived.get("completed_replacements") or 0)
                + len(replacements)
            ),
            "replacement_realized_pnl_usd": round(sum(
                number(position.get("realized_pnl_usd")) or 0.0
                for position in replacements
            ) + (number(money_archived.get("replacement_realized_pnl_usd")) or 0.0), 8),
            "officially_closed_positions": (
                int(money_archived.get("officially_closed") or 0)
                + len(official_positions)
            ),
            "officially_closed_positions_with_pnl": (
                int(money_archived.get("officially_closed_with_pnl") or 0)
                + len(reconciled_pnls)
            ),
            "officially_closed_positions_missing_pnl": (
                int(money_archived.get("officially_closed") or 0)
                + len(official_positions)
                - int(money_archived.get("officially_closed_with_pnl") or 0)
                - len(reconciled_pnls)
            ),
            "official_realized_pnl_usd": round(
                (number(money_archived.get("official_realized_pnl_usd")) or 0.0)
                + sum(reconciled_pnls), 8
            ),
            "official_realized_pnl_without_largest_winner_usd": round(
                (number(money_archived.get("official_realized_pnl_usd")) or 0.0)
                + sum(reconciled_pnls)
                - max(
                    number(money_archived.get("largest_official_winner_usd")) or 0.0,
                    largest_winner,
                ),
                8,
            ),
            "largest_official_winner_usd": round(max(
                number(money_archived.get("largest_official_winner_usd")) or 0.0,
                largest_winner,
            ), 8),
        },
        "events": events if include_records else [],
        "event_history_contract": state.get("event_history_contract") or {
            "full_history": "flip_paper_journal.jsonl",
            "runtime_tail_limit": EVENT_HISTORY_LIMIT,
            "archived_rows": int(archived.get("rows") or 0),
        },
        "positions": positions if include_records else [],
        "comparison_positions": comparison_positions if include_records else [],
        "comparison_history_contract": state.get("comparison_history_contract") or {
            "runtime": "legacy full history",
            "archive": None,
        },
        "money_history_contract": state.get("money_history_contract") or {
            "runtime": "legacy full history",
            "archive": None,
        },
        "observations": observations if include_records else [],
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }
    if not include_records:
        payload["record_contract"] = {
            "mode": "compact_runtime_report",
            "full_state": "flip_paper_contract_state.json",
            "full_event_history": "flip_paper_journal.jsonl",
            "positions_export": "FLIP_PAPER_LEARNING_POSITIONS.json",
            "reason": "avoid duplicating historical order books in RAM and disk",
        }
        payload["recent_positions"] = [
            _report_position_card(position)
            for position in positions[-50:]
            if isinstance(position, dict)
        ]
        payload["recent_comparison_positions"] = [
            _report_position_card(position)
            for position in comparison_positions[-50:]
            if isinstance(position, dict)
        ]
    return payload
