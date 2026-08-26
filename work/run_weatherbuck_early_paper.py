#!/usr/bin/env python3
"""Prospective paper execution for early WeatherBuck model-value observations.

The runner consumes only observations created after its own baseline. Every
observation remains visible, while one $1 paper exposure per city/date is
opened only when the selected basket has contemporaneous ask and depth proof.
It never sends Telegram messages or enables live, risk, or order paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# systemd executes this file by its absolute path, which otherwise puts only
# ``work/`` on sys.path. Add the project root before importing the shared
# paper contract so local tests and the real timer use the same module graph.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.degree_transition_shadow_contract import (
    Candidate,
    Position,
    Quote,
    evaluate_replacement,
)
from core.paper_decision_trace import build_decision_trace, weather_time
from flip_paper_contract import (
    empty_state,
    number,
    register_confirmed_flip,
    settle_position_token,
    update_exit_comparisons,
)

OUT = ROOT / "outputs"
SOURCE_FILENAME = "WEATHERBUCK_EARLY_VALUE.json"
STATE_FILENAME = "weatherbuck_early_paper_state.json"
REPORT_FILENAME = "WEATHERBUCK_EARLY_PAPER.json"
MARKDOWN_FILENAME = "WEATHERBUCK_EARLY_PAPER.md"
JOURNAL_FILENAME = "weatherbuck_early_paper_journal.jsonl"
SCHEMA = "weatherbuck_early_paper_v1"
PAPER_STAKE_USD = 1.0
FEE_RATE = 0.05
REPLACEMENT_MAX_QUOTE_AGE_SECONDS = 300.0
REPLACEMENT_MIN_SCORE_IMPROVEMENT = 0.15
ENTRY_MODE_ENABLED = "FORWARD_ENTRIES_ENABLED"
ENTRY_MODE_CLOSEOUT_ONLY = "CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN"
REPORT_MODE_FULL = "FULL_EVIDENCE_INLINE"
REPORT_MODE_COMPACT_CLOSEOUT = "COMPACT_CLOSEOUT_ONLY"


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    # Stream the compact payload. Building one equally large intermediate
    # string while the decoded state is resident pushed the bounded paper
    # observer into swap once its evidence grew to tens of megabytes.
    with incoming.open("w", encoding="utf-8") as stream:
        json.dump(
            value,
            stream,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        stream.write("\n")
    os.replace(incoming, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(value, encoding="utf-8")
    os.replace(incoming, path)


def append_journal(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def opportunity_id(row: dict[str, Any]) -> str:
    return str(
        row.get("opportunity_id")
        or "|".join(
            (
                str(row.get("station") or ""),
                str(row.get("market_date") or ""),
                str(row.get("bucket") or ""),
                str(row.get("opened_at_utc") or ""),
            )
        )
    )


def selected_basket(row: dict[str, Any]) -> dict[str, Any] | None:
    baskets = (row.get("current_plus_1_plus_2_ladder") or {}).get("baskets")
    for basket in baskets if isinstance(baskets, list) else []:
        if isinstance(basket, dict) and basket.get("selected_entry_token") is True:
            return basket
    return None


def observation_fingerprint(row: dict[str, Any]) -> str:
    basket = selected_basket(row) or {}
    quote = basket.get("latest_quote")
    quote = quote if isinstance(quote, dict) else {}
    model = row.get("model_explanation")
    model = model if isinstance(model, dict) else {}
    comparison = row.get("old_vs_three_step_comparison")
    comparison = comparison if isinstance(comparison, dict) else {}
    material = {
        "opportunity_id": opportunity_id(row),
        "token_id": basket.get("token_id"),
        "entry_ask": model.get("entry_ask"),
        "entry_ask_depth_usd": row.get("entry_ask_depth_usd"),
        "latest_quote_captured_at_utc": quote.get("captured_at_utc"),
        "latest_best_bid": quote.get("best_bid"),
        "latest_best_ask": quote.get("best_ask"),
        "latest_bid_depth_usd": quote.get("bid_depth_usd"),
        "latest_ask_depth_usd": quote.get("ask_depth_usd"),
        "three_step_choice": comparison.get("new_model_choice_bucket"),
        "physical_confirmation": row.get("physical_confirmation"),
        "official_token_payout": row.get("official_token_payout"),
    }
    return hashlib.sha256(
        json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def bucket_aliases(value: Any) -> set[str]:
    text = str(value or "")
    aliases = {text}
    parsed = number(value)
    if parsed is not None:
        aliases.add(str(parsed))
        if parsed.is_integer():
            aliases.add(str(int(parsed)))
    return aliases


def row_matches_three_step_choice(row: dict[str, Any]) -> bool:
    comparison = row.get("old_vs_three_step_comparison")
    comparison = comparison if isinstance(comparison, dict) else {}
    choice = comparison.get("new_model_choice_bucket")
    return bool(choice) and bool(
        bucket_aliases(row.get("bucket")) & bucket_aliases(choice)
    )


def quote_book(
    *,
    bucket: Any,
    token_id: Any,
    captured_at_utc: Any = None,
    best_bid: Any = None,
    best_ask: Any = None,
    bid_depth_usd: Any = None,
    ask_depth_usd: Any = None,
) -> dict[str, Any]:
    bid = number(best_bid)
    ask = number(best_ask)
    bid_usd = number(bid_depth_usd)
    ask_usd = number(ask_depth_usd)
    bid_shares = bid_usd / bid if bid and bid_usd is not None else None
    ask_shares = ask_usd / ask if ask and ask_usd is not None else None
    return {
        "bucket": number(bucket),
        "token_id": str(token_id or ""),
        "quote_captured_at_utc": str(captured_at_utc or ""),
        "probability": (
            round((bid + ask) / 2.0, 8)
            if bid is not None and ask is not None
            else bid if bid is not None else ask
        ),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth": bid_shares,
        "ask_depth": ask_shares,
        "bids": (
            [{"price": bid, "size": bid_shares}]
            if bid is not None and bid_shares is not None and bid_shares > 0
            else []
        ),
        "asks": (
            [{"price": ask, "size": ask_shares}]
            if ask is not None and ask_shares is not None and ask_shares > 0
            else []
        ),
    }


def entry_book(row: dict[str, Any]) -> dict[str, Any]:
    basket = selected_basket(row) or {}
    model = row.get("model_explanation")
    model = model if isinstance(model, dict) else {}
    return quote_book(
        bucket=basket.get("bucket_center_native") or row.get("bucket"),
        token_id=basket.get("token_id"),
        captured_at_utc=row.get("opened_at_utc"),
        best_ask=model.get("entry_ask"),
        ask_depth_usd=row.get("entry_ask_depth_usd"),
    )


def latest_book(row: dict[str, Any]) -> dict[str, Any]:
    basket = selected_basket(row) or {}
    quote = basket.get("latest_quote")
    quote = quote if isinstance(quote, dict) else {}
    return quote_book(
        bucket=basket.get("bucket_center_native") or row.get("bucket"),
        token_id=basket.get("token_id"),
        captured_at_utc=quote.get("captured_at_utc"),
        best_bid=quote.get("best_bid"),
        best_ask=quote.get("best_ask"),
        bid_depth_usd=quote.get("bid_depth_usd"),
        ask_depth_usd=quote.get("ask_depth_usd"),
    )


def transition_entry_book(row: dict[str, Any]) -> dict[str, Any]:
    """Use the newly observed quote, never the opportunity's old model price."""
    return latest_book(row)


def market_key(row: dict[str, Any]) -> str:
    return f"{row.get('city')}|{row.get('market_date')}"


def model_edge(row: dict[str, Any]) -> float:
    value = number(
        (row.get("model_explanation") or {}).get("probability_minus_ask")
    )
    return value if value is not None else -2.0


def quote_age_seconds(book: dict[str, Any], cycle_at_utc: str) -> float:
    captured = parse_time(
        book.get("quote_captured_at_utc") or book.get("_captured_at_utc")
    )
    cycle = parse_time(cycle_at_utc)
    if captured is None or cycle is None:
        return REPLACEMENT_MAX_QUOTE_AGE_SECONDS + 1.0
    return max(0.0, (cycle - captured).total_seconds())


def quote_for_replacement(book: dict[str, Any], cycle_at_utc: str) -> Quote:
    bid = number(book.get("best_bid"))
    ask = number(book.get("best_ask"))
    bid_shares = number(book.get("bid_depth")) or 0.0
    ask_shares = number(book.get("ask_depth")) or 0.0
    return Quote(
        bid=bid,
        ask=ask,
        bid_depth_usd=bid_shares * bid if bid is not None else 0.0,
        ask_depth_usd=ask_shares * ask if ask is not None else 0.0,
        age_seconds=quote_age_seconds(book, cycle_at_utc),
    )


def weather_max_evidence(row: dict[str, Any]) -> tuple[float | None, bool, str]:
    confirmation = row.get("physical_confirmation")
    confirmation = confirmation if isinstance(confirmation, dict) else {}
    weather = confirmation.get("weather_facts")
    weather = weather if isinstance(weather, dict) else {}
    observed = next(
        (
            value
            for value in (
                number(confirmation.get("observed_max")),
                number(confirmation.get("current_max")),
                number(weather.get("observed_max")),
                number(weather.get("current_max")),
            )
            if value is not None
        ),
        None,
    )
    status = str(
        confirmation.get("max_confirmation")
        or confirmation.get("confirmation_level")
        or "provisional"
    ).lower()
    if status not in {"provisional", "repeated", "official"}:
        status = "provisional"
    physically_confirmed = bool(
        confirmation.get("physically_confirmed") is True
        or confirmation.get("bucket_reached") is True
        or row.get("physically_confirmed_later") is True
    )
    return observed, physically_confirmed, status


def replacement_candidate(
    row: dict[str, Any],
    book: dict[str, Any],
    cycle_at_utc: str,
    *,
    score: float,
) -> Candidate:
    bucket = number(book.get("bucket")) or 0.0
    observed, physically_confirmed, confirmation = weather_max_evidence(row)
    unit = str(
        (row.get("current_plus_1_plus_2_ladder") or {}).get("market_unit")
        or "C"
    ).upper()
    half_width = 1.0 if unit == "F" else 0.5
    return Candidate(
        city=str(row.get("city") or ""),
        market_date=str(row.get("market_date") or ""),
        bucket=bucket,
        unit=unit,
        side="YES",
        quote=quote_for_replacement(book, cycle_at_utc),
        expected_probability=number(
            (row.get("model_explanation") or {}).get("bucket_probability")
        ),
        observed_max=observed,
        physically_confirmed=physically_confirmed,
        bucket_low=bucket - half_width,
        bucket_high=bucket + half_width,
        token_id=str(book.get("token_id") or ""),
        score=score,
        reason="weatherbuck_early_candidate",
        max_confirmation=confirmation,
    )


def calculated_replacement(
    active: dict[str, Any],
    selected: dict[str, Any],
    selected_book: dict[str, Any],
    market_books: dict[float, dict[str, Any]],
    cycle_at_utc: str,
):
    active_bucket = number(active.get("bucket"))
    active_book = market_books.get(active_bucket) if active_bucket is not None else None
    if not isinstance(active_book, dict):
        active_book = {}
    unit = str(
        (selected.get("current_plus_1_plus_2_ladder") or {}).get("market_unit")
        or "C"
    ).upper()
    half_width = 1.0 if unit == "F" else 0.5
    active_candidate = Candidate(
        city=str(active.get("city") or ""),
        market_date=str(active.get("market_date") or ""),
        bucket=active_bucket or 0.0,
        unit=unit,
        side="YES",
        quote=quote_for_replacement(active_book, cycle_at_utc),
        expected_probability=number(active.get("weatherbuck_model_probability")),
        observed_max=number(active.get("weatherbuck_observed_max")),
        physically_confirmed=bool(active.get("weatherbuck_physically_confirmed")),
        bucket_low=(active_bucket - half_width) if active_bucket is not None else None,
        bucket_high=(active_bucket + half_width) if active_bucket is not None else None,
        token_id=str(active.get("token_id") or ""),
        score=number(active.get("weatherbuck_model_edge")) or 0.0,
        reason="active_weatherbuck_position",
        max_confirmation=str(active.get("weatherbuck_max_confirmation") or "provisional"),
    )
    entry = active.get("entry") if isinstance(active.get("entry"), dict) else {}
    entry_price = number(entry.get("entry_price")) or 1.0
    entry_shares = number(entry.get("shares"))
    entry_notional = (
        entry_shares * entry_price
        if entry_shares is not None and entry_shares > 0
        else number(entry.get("entry_cash_usd"))
        or number(entry.get("total_cost_usd"))
        or PAPER_STAKE_USD
    )
    active_position = Position(
        candidate=active_candidate,
        stake_usd=entry_notional,
        entry_price=entry_price,
        entry_fee_usd=number(entry.get("entry_fee_usd")) or 0.0,
    )
    challenger = replacement_candidate(
        selected,
        selected_book,
        cycle_at_utc,
        score=model_edge(selected),
    )
    return evaluate_replacement(
        active_position,
        challenger,
        budget_usd=PAPER_STAKE_USD,
        fee_rate=FEE_RATE,
        min_score_improvement=REPLACEMENT_MIN_SCORE_IMPROVEMENT,
        max_age_seconds=REPLACEMENT_MAX_QUOTE_AGE_SECONDS,
    )


def initial_state(
    source: dict[str, Any],
    started_at_utc: str,
    *,
    new_entries_allowed: bool = True,
) -> dict[str, Any]:
    state = empty_state()
    state.update(
        {
            "schema_version": SCHEMA,
            "started_at_utc": started_at_utc,
            "updated_at_utc": started_at_utc,
            "seen_opportunity_ids": sorted(
                opportunity_id(row)
                for row in source.get("rows") or []
                if isinstance(row, dict)
            ),
            "seen_observation_fingerprints": sorted(
                observation_fingerprint(row)
                for row in source.get("rows") or []
                if isinstance(row, dict)
            ),
            "baseline_observations": len(source.get("rows") or []),
            "observations_seen_after_baseline": 0,
            "new_observations_last_cycle": 0,
            "observation_counter_started_at_utc": started_at_utc,
            "paper_only": True,
            "live_permission": False,
            "telegram_permission": False,
            "order_permission": False,
            "entry_mode": (
                ENTRY_MODE_ENABLED
                if new_entries_allowed
                else ENTRY_MODE_CLOSEOUT_ONLY
            ),
        }
    )
    return state


def build_latest_books(
    rows: list[dict[str, Any]],
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[str, dict[float, dict[str, Any]]],
    dict[str, dict[str, Any]],
]:
    by_token: dict[tuple[str, str], dict[str, Any]] = {}
    by_market: dict[str, dict[float, dict[str, Any]]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        by_id[opportunity_id(row)] = row
        basket = selected_basket(row)
        if basket is None:
            continue
        token = str(basket.get("token_id") or "")
        if not token:
            continue
        book = latest_book(row)
        captured = str((basket.get("latest_quote") or {}).get("captured_at_utc") or "")
        current = by_token.get((market_key(row), token))
        if current is None or captured >= str(current.get("_captured_at_utc") or ""):
            book["_captured_at_utc"] = captured
            by_token[(market_key(row), token)] = book
            center = number(book.get("bucket"))
            if center is not None:
                by_market.setdefault(market_key(row), {})[center] = book
    return by_token, by_market, by_id


def build_closeout_indexes(
    rows: list[dict[str, Any]],
    positions: list[dict[str, Any]],
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[str, dict[str, Any]],
]:
    """Project source rows to exact identities owned by open positions.

    A closeout-only cycle has no authority to discover or evaluate a new
    entry. It only needs the source opportunity and exact token already
    frozen on each open position. Keeping that boundary here prevents the
    legacy closeout observer from rebuilding all market ladders.
    """
    open_positions = [
        position
        for position in positions
        if isinstance(position, dict) and position.get("status") == "open"
    ]
    needed_opportunities = {
        str(position.get("source_opportunity_id") or "")
        for position in open_positions
        if position.get("source_opportunity_id")
    }
    needed_tokens = {
        (
            f"{position.get('city')}|{position.get('market_date')}",
            str(position.get("token_id") or ""),
        )
        for position in open_positions
        if position.get("token_id")
    }
    by_token: dict[tuple[str, str], dict[str, Any]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        row_id = opportunity_id(row)
        if row_id in needed_opportunities:
            by_id[row_id] = row
        basket = selected_basket(row)
        if basket is None:
            continue
        token = str(basket.get("token_id") or "")
        key = (market_key(row), token)
        if key not in needed_tokens:
            continue
        book = latest_book(row)
        captured = str((basket.get("latest_quote") or {}).get("captured_at_utc") or "")
        current = by_token.get(key)
        if current is None or captured >= str(current.get("_captured_at_utc") or ""):
            book["_captured_at_utc"] = captured
            by_token[key] = book
    return by_token, by_id


def lane_statuses(position: dict[str, Any]) -> dict[str, str]:
    return {
        name: str(lane.get("status") or "")
        for name, lane in (position.get("exit_lanes") or {}).items()
        if isinstance(lane, dict)
    }


def update_existing_positions(
    state: dict[str, Any],
    rows: list[dict[str, Any]],
    journal: list[dict[str, Any]],
    cycle_at_utc: str,
    *,
    closeout_only: bool = False,
) -> None:
    if closeout_only:
        by_token, by_id = build_closeout_indexes(
            rows,
            [row for row in state.get("positions") or [] if isinstance(row, dict)],
        )
    else:
        by_token, _, by_id = build_latest_books(rows)
    for position in state.get("positions") or []:
        if position.get("status") != "open":
            continue
        row = by_id.get(str(position.get("source_opportunity_id") or ""))
        if row is None:
            continue
        payout = number(row.get("official_token_payout"))
        if payout in {0.0, 1.0}:
            settle_position_token(state, position, payout, cycle_at_utc, FEE_RATE)
            journal.append(
                {
                    "event": "official_settlement",
                    "at_utc": cycle_at_utc,
                    "position_id": position.get("position_id"),
                    "token_payout": payout,
                    "hold_pnl_usd": (position.get("hold") or {}).get("pnl_usd"),
                }
            )
            continue
        key = f"{position.get('city')}|{position.get('market_date')}"
        book = by_token.get((key, str(position.get("token_id") or "")))
        if not isinstance(book, dict):
            continue
        before = lane_statuses(position)
        confirmation = row.get("physical_confirmation")
        observed_max, physically_confirmed, max_confirmation = weather_max_evidence(
            row
        )
        position["weatherbuck_observed_max"] = observed_max
        position["weatherbuck_physically_confirmed"] = physically_confirmed
        position["weatherbuck_max_confirmation"] = max_confirmation
        update_exit_comparisons(
            position,
            book,
            str(book.get("_captured_at_utc") or cycle_at_utc),
            FEE_RATE,
            physical_confirmation=(
                confirmation if isinstance(confirmation, dict) else None
            ),
            weather_facts=(confirmation or {}).get("weather_facts")
            if isinstance(confirmation, dict)
            else None,
        )
        after = lane_statuses(position)
        for lane, status in after.items():
            if status != before.get(lane) and status == "closed_simulated":
                journal.append(
                    {
                        "event": "paper_exit_lane_closed",
                        "at_utc": cycle_at_utc,
                        "position_id": position.get("position_id"),
                        "lane": lane,
                        "exit": deepcopy(
                            ((position.get("exit_lanes") or {}).get(lane) or {}).get(
                                "exit"
                            )
                        ),
                    }
                )


def opening_reason(
    row: dict[str, Any], book: dict[str, Any] | None = None
) -> str | None:
    if number(row.get("official_token_payout")) in {0.0, 1.0}:
        return "official_market_already_settled"
    if not row_matches_three_step_choice(row):
        return "three_step_prefers_adjacent_without_entry_time_book"
    basket = selected_basket(row)
    if basket is None or not basket.get("token_id"):
        return "selected_token_missing"
    book = book or entry_book(row)
    ask = number(book.get("best_ask"))
    depth = number(book.get("ask_depth"))
    if ask is None or not 0 < ask < 1:
        return "entry_ask_missing"
    if depth is None or depth + 1e-9 < PAPER_STAKE_USD / ask:
        return "entry_depth_insufficient"
    if number((row.get("model_explanation") or {}).get("probability_minus_ask")) is None:
        return "model_edge_missing"
    return None


def early_event(
    row: dict[str, Any],
    state: dict[str, Any],
    market_books: dict[str, dict[float, dict[str, Any]]],
    book: dict[str, Any] | None = None,
    paper_at_utc: str | None = None,
) -> dict[str, Any]:
    book = book or entry_book(row)
    key = market_key(row)
    active_id = (state.get("active_exposures") or {}).get(key)
    active = next(
        (
            position
            for position in state.get("positions") or []
            if position.get("position_id") == active_id
            and position.get("status") == "open"
        ),
        None,
    )
    old_bucket = number((active or {}).get("bucket"))
    new_bucket = number(book.get("bucket"))
    opened = str(row.get("opened_at_utc") or "")
    explanation = row.get("model_explanation") or {}
    revision = row.get("early_vs_latest_model") or {}
    weather_facts = deepcopy(explanation.get("entry_weather_evidence") or {})
    decision_trace = build_decision_trace(
        city=row.get("city"),
        market_date=row.get("market_date"),
        token_id=book.get("token_id"),
        bucket=book.get("bucket"),
        weather_at_utc=weather_time(weather_facts),
        model_at_utc=(
            revision.get("latest_snapshot_at_utc")
            or explanation.get("snapshot_at_utc")
            or opened
        ),
        book_source_at_utc=book.get("quote_captured_at_utc"),
        book_captured_at_utc=(
            book.get("_captured_at_utc")
            or book.get("quote_captured_at_utc")
        ),
        paper_at_utc=paper_at_utc,
    )
    event = {
        "event_key": f"weatherbuck-early|{opportunity_id(row)}",
        "source_opportunity_id": opportunity_id(row),
        "captured_at_utc": opened,
        "city": row.get("city"),
        "station": row.get("station"),
        "market_date": row.get("market_date"),
        "old_leader_bucket": old_bucket,
        "new_neighbor_bucket": new_bucket,
        "new_token_id": book.get("token_id"),
        "direction": (
            "up"
            if old_bucket is not None and new_bucket is not None and new_bucket > old_bucket
            else "down"
            if old_bucket is not None and new_bucket is not None and new_bucket < old_bucket
            else "early_model_value"
        ),
        "stage": "prospective_early_value",
        "fee_rate": FEE_RATE,
        "fee_rate_source": "paper_contract_fixed_5pct",
        "weather_facts": weather_facts,
        "decision_trace": decision_trace,
        "execution": {
            "buy_new_ask": book.get("best_ask"),
            "buy_new_depth_shares": book.get("ask_depth"),
            "replacement_executable": False,
        },
        "_new_bucket_book": book,
        "_ladder_books": deepcopy(market_books.get(key) or {}),
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }
    return event


def process_cycle(
    state: dict[str, Any],
    source: dict[str, Any],
    cycle_at_utc: str,
    *,
    new_entries_allowed: bool = True,
) -> list[dict[str, Any]]:
    journal: list[dict[str, Any]] = []
    rows = [row for row in source.get("rows") or [] if isinstance(row, dict)]
    if "observations_seen_after_baseline" not in state:
        # A legacy state only retained a bounded tail, so its historical total
        # cannot be reconstructed honestly. Begin a clearly labelled counter.
        state["observations_seen_after_baseline"] = 0
        state["new_observations_last_cycle"] = 0
        state["observation_counter_started_at_utc"] = cycle_at_utc
    state["entry_mode"] = (
        ENTRY_MODE_ENABLED if new_entries_allowed else ENTRY_MODE_CLOSEOUT_ONLY
    )
    update_existing_positions(state, rows, journal, cycle_at_utc)
    _, market_books, _ = build_latest_books(rows)
    seen = set(str(value) for value in state.get("seen_opportunity_ids") or [])
    if "seen_observation_fingerprints" not in state:
        state["seen_observation_fingerprints"] = sorted(
            observation_fingerprint(row) for row in rows
        )
        state["fingerprint_baselined_at_utc"] = cycle_at_utc
        state["updated_at_utc"] = cycle_at_utc
        journal.append(
            {
                "event": "observation_fingerprint_baseline",
                "at_utc": cycle_at_utc,
                "rows": len(rows),
                "reason": "safe_state_migration_without_retroactive_entries",
            }
        )
        return journal
    fingerprints = set(
        str(value) for value in state.get("seen_observation_fingerprints") or []
    )
    new_rows: list[tuple[dict[str, Any], bool, dict[str, Any]]] = []
    for row in rows:
        fingerprint = observation_fingerprint(row)
        if fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        is_transition = opportunity_id(row) in seen
        seen.add(opportunity_id(row))
        book = transition_entry_book(row) if is_transition else entry_book(row)
        new_rows.append((row, is_transition, book))

    # Accounting only: a retained history tail must not be reported as newly
    # observed opportunities on every cycle.  This does not affect selection.
    state["new_observations_last_cycle"] = len(new_rows)
    state["observations_seen_after_baseline"] = int(
        state.get("observations_seen_after_baseline") or 0
    ) + len(new_rows)

    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for row, is_transition, book in new_rows:
        reason = opening_reason(row, book)
        if reason is None and not new_entries_allowed:
            reason = "closeout_only_new_entry_frozen"
        observation = {
            "event": (
                "early_value_state_transition"
                if is_transition
                else "early_value_observed"
            ),
            "at_utc": cycle_at_utc,
            "opportunity_id": opportunity_id(row),
            "city": row.get("city"),
            "market_date": row.get("market_date"),
            "bucket": row.get("bucket"),
            "opened_at_utc": row.get("opened_at_utc"),
            "source_entry_ask": (row.get("model_explanation") or {}).get("entry_ask"),
            "entry_ask": book.get("best_ask"),
            "entry_ask_depth_shares": book.get("ask_depth"),
            "entry_price_source": (
                "latest_verified_transition_quote"
                if is_transition
                else "entry_time_quote"
            ),
            "model_probability": (row.get("model_explanation") or {}).get(
                "bucket_probability"
            ),
            "model_edge": model_edge(row),
            "three_step_choice": (
                row.get("old_vs_three_step_comparison") or {}
            ).get("new_model_choice_bucket"),
            "paper_entry_reason": reason or "eligible",
            "decision_trace": build_decision_trace(
                city=row.get("city"),
                market_date=row.get("market_date"),
                token_id=book.get("token_id"),
                bucket=book.get("bucket"),
                weather_at_utc=weather_time(
                    (row.get("model_explanation") or {}).get(
                        "entry_weather_evidence"
                    )
                ),
                model_at_utc=(
                    (row.get("early_vs_latest_model") or {}).get(
                        "latest_snapshot_at_utc"
                    )
                    or (row.get("model_explanation") or {}).get(
                        "snapshot_at_utc"
                    )
                    or row.get("opened_at_utc")
                ),
                book_source_at_utc=book.get("quote_captured_at_utc"),
                book_captured_at_utc=(
                    book.get("_captured_at_utc")
                    or book.get("quote_captured_at_utc")
                ),
            ),
        }
        state.setdefault("observations", []).append(observation)
        journal.append(observation)
        if reason is None:
            grouped.setdefault(market_key(row), []).append((row, book))

    for key, candidates in grouped.items():
        selected, selected_book = max(
            candidates,
            key=lambda item: (
                model_edge(item[0]),
                -(number(item[1].get("best_ask")) or 2.0),
            ),
        )
        active_id = (state.get("active_exposures") or {}).get(key)
        active = next(
            (
                position
                for position in state.get("positions") or []
                if position.get("position_id") == active_id
                and position.get("status") == "open"
            ),
            None,
        )
        if (
            active is not None
            and str(active.get("token_id") or "")
            == str(selected_book.get("token_id") or "")
        ):
            duplicate = {
                "event": "same_bucket_repeat_observation",
                "at_utc": cycle_at_utc,
                "opportunity_id": opportunity_id(selected),
                "active_position_id": active.get("position_id"),
                "reason": "one_active_exposure_already_tracks_same_token",
            }
            state.setdefault("observations", []).append(duplicate)
            journal.append(duplicate)
            continue
        if active is not None:
            decision = calculated_replacement(
                active,
                selected,
                selected_book,
                market_books.get(key) or {},
                cycle_at_utc,
            )
            replacement_observation = {
                "event": "calculated_replacement_evaluated",
                "at_utc": cycle_at_utc,
                "opportunity_id": opportunity_id(selected),
                "active_position_id": active.get("position_id"),
                "old_bucket": active.get("bucket"),
                "new_bucket": selected_book.get("bucket"),
                "accepted": decision.accepted,
                "reason": decision.reason,
                "exit_value_usd": round(decision.exit_value_usd, 8),
                "switch_cost_usd": round(decision.switch_cost_usd, 8),
                "old_real_bid": (
                    market_books.get(key) or {}
                ).get(number(active.get("bucket")), {}).get("best_bid"),
                "new_real_ask": selected_book.get("best_ask"),
                "model_edge": model_edge(selected),
                "legacy_aggressive_would_replace": True,
                "paper_only": True,
                "decision_trace": build_decision_trace(
                    city=selected.get("city"),
                    market_date=selected.get("market_date"),
                    token_id=selected_book.get("token_id"),
                    bucket=selected_book.get("bucket"),
                    weather_at_utc=weather_time(
                        (selected.get("model_explanation") or {}).get(
                            "entry_weather_evidence"
                        )
                    ),
                    model_at_utc=(
                        (selected.get("early_vs_latest_model") or {}).get(
                            "latest_snapshot_at_utc"
                        )
                        or (selected.get("model_explanation") or {}).get(
                            "snapshot_at_utc"
                        )
                        or selected.get("opened_at_utc")
                    ),
                    book_source_at_utc=selected_book.get(
                        "quote_captured_at_utc"
                    ),
                    book_captured_at_utc=(
                        selected_book.get("_captured_at_utc")
                        or selected_book.get("quote_captured_at_utc")
                    ),
                    paper_at_utc=cycle_at_utc,
                ),
            }
            state.setdefault("observations", []).append(replacement_observation)
            journal.append(replacement_observation)
            if not decision.accepted:
                continue
        event = early_event(
            selected,
            state,
            market_books,
            selected_book,
            paper_at_utc=cycle_at_utc,
        )
        allocation = register_confirmed_flip(state, event, PAPER_STAKE_USD)
        allocation["source_opportunity_id"] = opportunity_id(selected)
        allocation["source_kind"] = "weatherbuck_early_probability_value"
        allocation["weatherbuck_model_probability"] = number(
            (selected.get("model_explanation") or {}).get("bucket_probability")
        )
        allocation["weatherbuck_model_edge"] = model_edge(selected)
        observed_max, physically_confirmed, max_confirmation = weather_max_evidence(
            selected
        )
        allocation["weatherbuck_observed_max"] = observed_max
        allocation["weatherbuck_physically_confirmed"] = physically_confirmed
        allocation["weatherbuck_max_confirmation"] = max_confirmation
        allocation["three_step_choice"] = (
            selected.get("old_vs_three_step_comparison") or {}
        ).get("new_model_choice_bucket")
        allocation["decision_trace"] = deepcopy(event.get("decision_trace"))
        journal.append(
            {
                "event": "paper_entry_result",
                "at_utc": cycle_at_utc,
                "market_key": key,
                "opportunity_id": opportunity_id(selected),
                "allocation": allocation.get("allocation"),
                "reason": allocation.get("reason"),
                "position_id": allocation.get("position_id"),
                "entry": deepcopy(allocation.get("entry")),
                "decision_trace": deepcopy(event.get("decision_trace")),
            }
        )
        for alternate, _alternate_book in candidates:
            if alternate is selected:
                continue
            state.setdefault("observations", []).append(
                {
                    "event": "same_cycle_alternate",
                    "at_utc": cycle_at_utc,
                    "opportunity_id": opportunity_id(alternate),
                    "selected_opportunity_id": opportunity_id(selected),
                    "reason": "one_active_exposure_per_city_date",
                }
            )

    state["seen_opportunity_ids"] = sorted(seen)
    state["seen_observation_fingerprints"] = sorted(fingerprints)
    state["updated_at_utc"] = cycle_at_utc
    if len(state.get("observations") or []) > 10000:
        state["observations"] = state["observations"][-10000:]
    return journal


def process_closeout_cycle(
    state: dict[str, Any],
    source: dict[str, Any],
    cycle_at_utc: str,
) -> list[dict[str, Any]]:
    """Accompany frozen positions without scanning the entry pipeline.

    The immutable journal and existing bounded state remain untouched except
    for real lifecycle/settlement mutations. New source observations are not
    fingerprinted, retained, grouped, or evaluated because closeout-only has
    no entry/replacement authority.
    """
    journal: list[dict[str, Any]] = []
    rows = [row for row in source.get("rows") or [] if isinstance(row, dict)]
    state["entry_mode"] = ENTRY_MODE_CLOSEOUT_ONLY
    state["new_observations_last_cycle"] = 0
    update_existing_positions(
        state,
        rows,
        journal,
        cycle_at_utc,
        closeout_only=True,
    )
    state["updated_at_utc"] = cycle_at_utc
    journal.append(
        {
            "event": "closeout_only_cycle_completed",
            "at_utc": cycle_at_utc,
            "open_positions": sum(
                isinstance(position, dict) and position.get("status") == "open"
                for position in state.get("positions") or []
            ),
            "new_entry_evaluations": 0,
            "entry_mutations": 0,
            "live_order_mutations": 0,
        }
    )
    return journal


def pnl_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "cases": 0,
            "pnl_after_costs_usd": 0.0,
            "pnl_without_largest_winner_usd": 0.0,
            "wins": 0,
            "losses": 0,
        }
    largest = max(values)
    return {
        "cases": len(values),
        "pnl_after_costs_usd": round(sum(values), 6),
        "pnl_without_largest_winner_usd": round(sum(values) - largest, 6),
        "largest_winner_usd": round(largest, 6),
        "wins": sum(value > 0 for value in values),
        "losses": sum(value < 0 for value in values),
    }


def lane_pnl(position: dict[str, Any], lane: str) -> float | None:
    if lane == "hold":
        return number((position.get("hold") or {}).get("pnl_usd"))
    target = (position.get("exit_lanes") or {}).get(lane)
    if not isinstance(target, dict) or target.get("status") != "closed_simulated":
        return None
    return number((target.get("exit") or {}).get("pnl_usd"))


def build_report(
    state: dict[str, Any],
    *,
    compact_closeout: bool = False,
) -> dict[str, Any]:
    positions = [row for row in state.get("positions") or [] if isinstance(row, dict)]
    exact_quote_time_positions = [
        position
        for position in positions
        if str(
            ((position.get("entry") or {}).get("book_evidence") or {}).get(
                "quote_captured_at_utc"
            )
            or ""
        )
    ]
    lanes = {
        lane: pnl_stats(
            [
                value
                for position in positions
                if (value := lane_pnl(position, lane)) is not None
            ]
        )
        for lane in ("quick", "profit_25", "profit_75", "physical_confirmation", "hold")
    }
    reasons = Counter(
        str(row.get("paper_entry_reason") or row.get("reason") or "unknown")
        for row in state.get("observations") or []
        if isinstance(row, dict)
    )
    replacements = [
        position for position in positions if position.get("status") == "closed_replaced"
    ]
    report = {
        "schema_version": SCHEMA,
        "generated_at_utc": state.get("updated_at_utc"),
        "prospective_started_at_utc": state.get("started_at_utc"),
        "paper_only": True,
        "entry_mode": state.get("entry_mode", ENTRY_MODE_ENABLED),
        "report_mode": (
            REPORT_MODE_COMPACT_CLOSEOUT
            if compact_closeout
            else REPORT_MODE_FULL
        ),
        "summary": {
            "entry_mode": state.get("entry_mode", ENTRY_MODE_ENABLED),
            "baseline_observations_not_opened": state.get("baseline_observations", 0),
            "new_observations_last_cycle": int(
                state.get("new_observations_last_cycle") or 0
            ),
            "observations_seen_after_baseline": int(
                state.get("observations_seen_after_baseline") or 0
            ),
            "observation_counter_started_at_utc": state.get(
                "observation_counter_started_at_utc"
            ),
            "observations_retained": len(state.get("observations") or []),
            "money_positions": len(positions),
            "exact_entry_quote_time_positions": len(exact_quote_time_positions),
            "legacy_positions_without_exact_quote_time": (
                len(positions) - len(exact_quote_time_positions)
            ),
            "clean_sample_officially_closed": sum(
                position.get("status") == "closed_official"
                for position in exact_quote_time_positions
            ),
            "open_positions": sum(position.get("status") == "open" for position in positions),
            "officially_closed": sum(
                position.get("status") == "closed_official" for position in positions
            ),
            "completed_replacements": len(replacements),
            "replacement_realized_pnl_usd": round(
                sum(number(position.get("realized_pnl_usd")) or 0.0 for position in replacements),
                6,
            ),
            "entry_observation_reasons": dict(reasons),
            "exit_comparisons": lanes,
            "safety": (
                "paper-only; all observations kept; one active exposure per city/date; "
                "no Telegram/live/risk/order influence"
            ),
        },
        "telegram_permission": False,
        "live_permission": False,
        "risk_permission": False,
        "order_permission": False,
    }
    if compact_closeout:
        report["evidence_storage"] = {
            "positions": STATE_FILENAME,
            "bounded_observations": STATE_FILENAME,
            "immutable_events": JOURNAL_FILENAME,
            "positions_inline": False,
            "observations_inline": False,
        }
    else:
        report["positions"] = positions
        report["observations"] = state.get("observations") or []
    return report


def render(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# WeatherBuck: ранний бумажный вход",
        "",
        f"- начало новой выборки: `{report.get('prospective_started_at_utc')}`",
        f"- режим входов: `{summary.get('entry_mode', report.get('entry_mode'))}`",
        f"- режим отчёта: `{report.get('report_mode', REPORT_MODE_FULL)}`",
        f"- старых наблюдений только в базе: `{summary['baseline_observations_not_opened']}`",
        f"- новых наблюдений за последний цикл: `{summary['new_observations_last_cycle']}`",
        "- наблюдений с начала точного счётчика: "
        f"`{summary['observations_seen_after_baseline']}` "
        f"(с `{summary['observation_counter_started_at_utc']}`)",
        f"- сохранено последних наблюдений: `{summary['observations_retained']}`",
        f"- бумажных позиций: `{summary['money_positions']}`",
        (
            "- с точным временем исполнимой цены: "
            f"`{summary['exact_entry_quote_time_positions']}`"
        ),
        (
            "- старая контрольная выборка без точного времени цены: "
            f"`{summary['legacy_positions_without_exact_quote_time']}`"
        ),
        (
            "- официально закрыто в чистой выборке: "
            f"`{summary['clean_sample_officially_closed']}`"
        ),
        f"- открыто: `{summary['open_positions']}`",
        f"- официально закрыто: `{summary['officially_closed']}`",
        f"- безопасность: `{summary['safety']}`",
        "",
        "| Выход | Случаи | PnL после расходов | Без крупнейшего |",
        "|---|---:|---:|---:|",
    ]
    for lane, stats in summary["exit_comparisons"].items():
        lines.append(
            f"| {lane} | {stats['cases']} | ${stats['pnl_after_costs_usd']} | "
            f"${stats['pnl_without_largest_winner_usd']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument(
        "--closeout-only",
        action="store_true",
        help=(
            "freeze all new/replacement paper entries while continuing exact-token "
            "TP-lane and official-settlement accompaniment of existing positions"
        ),
    )
    args = parser.parse_args()
    source = read_json(args.outputs / SOURCE_FILENAME)
    now = utc_now()
    state_path = args.outputs / STATE_FILENAME
    state = read_json(state_path)
    if state.get("schema_version") != SCHEMA:
        state = initial_state(
            source,
            now,
            new_entries_allowed=not args.closeout_only,
        )
        journal = [
            {
                "event": "prospective_baseline_created",
                "at_utc": now,
                "observations_not_opened": state["baseline_observations"],
            }
        ]
    elif args.closeout_only:
        journal = process_closeout_cycle(state, source, now)
    else:
        journal = process_cycle(state, source, now)
    report = build_report(state, compact_closeout=args.closeout_only)
    atomic_json(state_path, state)
    atomic_json(args.outputs / REPORT_FILENAME, report)
    atomic_text(args.outputs / MARKDOWN_FILENAME, render(report))
    append_journal(args.outputs / JOURNAL_FILENAME, journal)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
