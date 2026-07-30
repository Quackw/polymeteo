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
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flip_paper_contract import (
    empty_state,
    number,
    register_confirmed_flip,
    settle_position_token,
    update_exit_comparisons,
)


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SOURCE_FILENAME = "WEATHERBUCK_EARLY_VALUE.json"
STATE_FILENAME = "weatherbuck_early_paper_state.json"
REPORT_FILENAME = "WEATHERBUCK_EARLY_PAPER.json"
MARKDOWN_FILENAME = "WEATHERBUCK_EARLY_PAPER.md"
JOURNAL_FILENAME = "weatherbuck_early_paper_journal.jsonl"
SCHEMA = "weatherbuck_early_paper_v1"
PAPER_STAKE_USD = 1.0
FEE_RATE = 0.05


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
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
    return number((row.get("model_explanation") or {}).get("probability_minus_ask")) or -2.0


def initial_state(source: dict[str, Any], started_at_utc: str) -> dict[str, Any]:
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
) -> None:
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
        "weather_facts": deepcopy(
            (row.get("model_explanation") or {}).get("entry_weather_evidence") or {}
        ),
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
) -> list[dict[str, Any]]:
    journal: list[dict[str, Any]] = []
    rows = [row for row in source.get("rows") or [] if isinstance(row, dict)]
    if "observations_seen_after_baseline" not in state:
        # A legacy state only retained a bounded tail, so its historical total
        # cannot be reconstructed honestly. Begin a clearly labelled counter.
        state["observations_seen_after_baseline"] = 0
        state["new_observations_last_cycle"] = 0
        state["observation_counter_started_at_utc"] = cycle_at_utc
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
        event = early_event(selected, state, market_books, selected_book)
        allocation = register_confirmed_flip(state, event, PAPER_STAKE_USD)
        allocation["source_opportunity_id"] = opportunity_id(selected)
        allocation["source_kind"] = "weatherbuck_early_probability_value"
        allocation["three_step_choice"] = (
            selected.get("old_vs_three_step_comparison") or {}
        ).get("new_model_choice_bucket")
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


def build_report(state: dict[str, Any]) -> dict[str, Any]:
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
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": state.get("updated_at_utc"),
        "prospective_started_at_utc": state.get("started_at_utc"),
        "paper_only": True,
        "summary": {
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
        "positions": positions,
        "observations": state.get("observations") or [],
        "telegram_permission": False,
        "live_permission": False,
        "risk_permission": False,
        "order_permission": False,
    }


def render(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# WeatherBuck: ранний бумажный вход",
        "",
        f"- начало новой выборки: `{report.get('prospective_started_at_utc')}`",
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
    args = parser.parse_args()
    source = read_json(args.outputs / SOURCE_FILENAME)
    now = utc_now()
    state_path = args.outputs / STATE_FILENAME
    state = read_json(state_path)
    if state.get("schema_version") != SCHEMA:
        state = initial_state(source, now)
        journal = [
            {
                "event": "prospective_baseline_created",
                "at_utc": now,
                "observations_not_opened": state["baseline_observations"],
            }
        ]
    else:
        journal = process_cycle(state, source, now)
    report = build_report(state)
    atomic_json(state_path, state)
    atomic_json(args.outputs / REPORT_FILENAME, report)
    atomic_text(args.outputs / MARKDOWN_FILENAME, render(report))
    append_journal(args.outputs / JOURNAL_FILENAME, journal)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
