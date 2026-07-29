#!/usr/bin/env python3
"""Execute the compact one-city portfolio through a paper-only order lifecycle."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_one_active_degree_city_shadow import parse_time
from work.run_next_degree_limit_entry_shadow import (
    atomic_json,
    expire_orders,
    normalized_book,
    place_orders,
    read_appended,
    sell_fill,
    update_order,
)
from work.decision_weather_passport import build_passport
from work.pair_settlement import CACHE_NAME as SETTLEMENT_CACHE_NAME
from work.pair_settlement import token_settlements


OUT = ROOT / "outputs"
SOURCE_NAME = "COMPACT_STRATEGY_PORTFOLIO_SHADOW.json"
STATE_NAME = "compact_portfolio_execution_shadow_state.json"
REPORT_NAME = "COMPACT_PORTFOLIO_EXECUTION_SHADOW.json"
CLOSEOUT_REPORT_NAME = "COMPACT_PORTFOLIO_CLOSEOUT_REPORT.json"
BOOK_DIR_NAME = "temperature_ladder_books"
MAX_CANDIDATE_AGE_SECONDS = 10 * 60
NEIGHBOR_CAPTURE_WINDOW_SECONDS = 12
NEIGHBOR_CAPTURE_TAIL_BYTES = 512 * 1024
# A newly selected token must have a recent executable book.  Scanning the
# default 32 MiB bootstrap tail for both UTC days can take longer than the
# short physical-weather signal itself on the small observer VPS.  Eight MiB
# covers several recent book cycles while deliberately refusing stale history.
MISSING_BOOK_BOOTSTRAP_BYTES = 8 * 1024 * 1024
MAX_REPLACEMENT_BOOK_AGE_SECONDS = 90
EXIT_CONTRACT_VERSION = "profit_25_50_90_hold_v1"
EXIT_LANE_TARGETS = {
    "profit_25": 0.25,
    "profit_50": 0.50,
    "profit_90": 0.90,
}
ACTIVE_EXPOSURE_STATUSES = {
    "resting",
    "fallback_waiting_fresh_book",
    "filled",
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def active_candidates(payload: dict[str, Any], generated: datetime) -> list[dict[str, Any]]:
    result = []
    for source in payload.get("selected", []):
        if not isinstance(source, dict) or source.get("closed") is True:
            continue
        opened = parse_time(source.get("opened_at_utc"))
        token = str(source.get("token_id") or "")
        if opened is None or not token:
            continue
        age = (generated - opened).total_seconds()
        if not 0 <= age <= MAX_CANDIDATE_AGE_SECONDS:
            continue
        result.append({
            "candidate_key": str(source.get("candidate_id")),
            "trace_id": str(source.get("candidate_id")),
            "strategy_id": source.get("strategy_id"),
            "city": source.get("city"), "station": source.get("station"),
            "date": source.get("date"), "target_bucket": source.get("bucket"),
            "side": source.get("side"), "token_id": token,
            "selector_score": source.get("selector_score"),
            "selector_decision": source.get("selector_decision"),
            "source_role_contract": source.get("source_role_contract"),
            "event_url": source.get("event_url"),
            "event_slug": source.get("event_slug"),
        })
    return result


def decorate_order(
    order: dict[str, Any],
    candidate: dict[str, Any],
    book: dict[str, Any],
    generated: datetime,
    outputs: Path,
    book_paths: list[Path] | None = None,
    *,
    immediate_baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    order.update({
        "trace_id": candidate.get("trace_id"),
        "strategy_id": candidate.get("strategy_id"),
        "source_role_contract": candidate.get("source_role_contract"),
        "event_url": candidate.get("event_url"),
        "event_slug": candidate.get("event_slug"),
        "selector_score": candidate.get("selector_score"),
        "selector_decision": candidate.get("selector_decision"),
        "decision_to_order_chain_complete": True,
        "telegram_sent": False,
        "real_order_sent": False,
        "immediate_market_baseline": {
            "fully_filled": immediate_baseline is not None,
            "avg_price": immediate_baseline.get("fill_price") if immediate_baseline else None,
            "entry_cash_usd": immediate_baseline.get("entry_cash_usd") if immediate_baseline else None,
        },
        # Evidence only.  It has no effect on candidate selection or execution.
        "decision_weather_passport": build_passport(
            outputs, candidate, book, generated.isoformat(),
            neighbor_ladder(book_paths or [], book),
        ),
    })
    ensure_exit_lanes(order)
    return order


def hybrid_order(
    candidate: dict[str, Any], book: dict[str, Any], generated: datetime, outputs: Path,
    book_paths: list[Path] | None = None,
) -> dict[str, Any] | None:
    policies = place_orders(candidate, book, generated)
    hybrid = next((row for row in policies if row.get("policy") == "hybrid_limit_then_market"), None)
    if hybrid is None:
        return None
    baseline = next((row for row in policies if row.get("policy") == "immediate_market"), None)
    return decorate_order(
        hybrid, candidate, book, generated, outputs, book_paths,
        immediate_baseline=baseline,
    )


def ensure_exit_lanes(order: dict[str, Any]) -> dict[str, dict[str, Any]]:
    lanes = order.get("exit_lanes")
    if not isinstance(lanes, dict):
        if not order.get("filled_at_utc"):
            return {}
        lanes = {}
        order["exit_lanes"] = lanes
    for name, target in EXIT_LANE_TARGETS.items():
        if name not in lanes:
            lanes[name] = {
                "name": name,
                "status": "OPEN",
                "target_return": target,
                "requires_real_executable_bid": True,
            }
    if "hold" not in lanes:
        lanes["hold"] = {
            "name": "hold",
            "status": "OFFICIAL_PENDING",
            "official_settlement_only": True,
        }
    if (
        order.get("status") == "closed_tp25"
        and order.get("realized_pnl_usd") is not None
        and lanes["profit_25"].get("realized_pnl_usd") is None
    ):
        lanes["profit_25"].update({
            "status": "CLOSED_DEPTH_PROVEN",
            "closed_at_utc": order.get("closed_at_utc"),
            "realized_pnl_usd": order.get("realized_pnl_usd"),
            "migration_note": "legacy_tp25_proof_before_current_exit_contract",
        })
    if order.get("official_settlement_confirmed") is True:
        hold = lanes.get("hold")
        if isinstance(hold, dict) and hold.get("status") == "OFFICIAL_PENDING":
            hold.update({
                "status": "CLOSED_OFFICIAL",
                "closed_at_utc": order.get("official_settlement_at_utc") or order.get("closed_at_utc"),
                "official_settlement_value": order.get("official_settlement_value"),
                "realized_pnl_usd": order.get("realized_pnl_usd"),
                "migration_note": "derived_from_existing_official_closeout",
            })
    return lanes


def quarantine_unreconstructable_legacy_lanes(
    order: dict[str, Any],
    exit_contract_started_at_utc: object,
) -> None:
    """Never invent first-exit prices for positions filled before this runtime."""
    filled = parse_time(order.get("filled_at_utc"))
    started = parse_time(exit_contract_started_at_utc)
    if filled is None or started is None or filled >= started:
        return
    lanes = ensure_exit_lanes(order)
    for name in ("profit_50", "profit_90"):
        lane = lanes.get(name)
        if not isinstance(lane, dict):
            continue
        lane.clear()
        lane.update({
            "name": name,
            "status": "LEGACY_NOT_RECONSTRUCTABLE",
            "requires_real_executable_bid": True,
            "observation_note": "not_reconstructable_before_current_exit_contract",
        })


def record_exit_lanes(order: dict[str, Any], row: dict[str, Any]) -> None:
    captured = parse_time(row.get("captured_at_utc"))
    filled = parse_time(order.get("filled_at_utc"))
    if captured is None or filled is None or captured <= filled:
        return
    fill = sell_fill(row, float(order.get("requested_shares") or 0.0))
    if not fill.get("fully_filled"):
        return
    entry_cash = float(order.get("entry_cash_usd") or order.get("stake_usd") or 0.0)
    pnl = round(float(fill["net_proceeds_usd"]) - entry_cash, 8)
    order["latest_executable_pnl_usd"] = pnl
    prior = order.get("max_executable_pnl_usd")
    if prior is None or pnl > float(prior):
        order["max_executable_pnl_usd"] = pnl
        order["max_executable_at_utc"] = captured.isoformat()
    lanes = ensure_exit_lanes(order)
    for name, target in EXIT_LANE_TARGETS.items():
        lane = lanes.get(name)
        if not isinstance(lane, dict) or lane.get("status") != "OPEN":
            continue
        target_base = float(
            order.get("entry_cash_usd") or order.get("stake_usd") or 0.0
        )
        reached = pnl + 1e-9 >= target_base * float(target)
        if reached:
            lane.update({
                "status": "CLOSED_DEPTH_PROVEN",
                "closed_at_utc": captured.isoformat(),
                "realized_pnl_usd": pnl,
                "exit_fill": fill,
            })


def update_compact_order(order: dict[str, Any], row: dict[str, Any]) -> None:
    if order.get("status") in {"resting", "fallback_waiting_fresh_book"}:
        update_order(order, row)
        ensure_exit_lanes(order)
        return
    if order.get("filled_at_utc") and order.get("official_settlement_confirmed") is not True:
        record_exit_lanes(order, row)


def needs_exit_lane_observation(order: dict[str, Any]) -> bool:
    if not order.get("filled_at_utc") or order.get("official_settlement_confirmed") is True:
        return False
    lanes = ensure_exit_lanes(order)
    return any(
        isinstance(lanes.get(name), dict) and lanes[name].get("status") == "OPEN"
        for name in EXIT_LANE_TARGETS
    )


def execution_metrics(orders: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [
        row for row in orders
        if row.get("status") in {"closed_tp25", "closed_official", "closed_replaced"}
    ]
    lane_results: dict[str, dict[str, Any]] = {}
    for lane_name in (*EXIT_LANE_TARGETS, "hold"):
        values = []
        for row in orders:
            lanes = ensure_exit_lanes(row) if row.get("filled_at_utc") else row.get("exit_lanes")
            lane = lanes.get(lane_name) if isinstance(lanes, dict) else None
            if not isinstance(lane, dict) or lane.get("realized_pnl_usd") is None:
                continue
            values.append(float(lane["realized_pnl_usd"]))
        lane_results[lane_name] = {
            "cases": len(values),
            "pnl_after_costs_usd": round(sum(values), 6),
            "pnl_without_largest_winner_usd": (
                round(sum(values) - max(values), 6) if values else 0.0
            ),
        }
    return {
        "order_intents": len(orders),
        "resting": sum(row.get("status") == "resting" for row in orders),
        "filled": sum(bool(row.get("filled_at_utc")) for row in orders),
        "closed": len(closed),
        "closed_tp25": sum(row.get("status") == "closed_tp25" for row in closed),
        "closed_official": sum(row.get("status") == "closed_official" for row in closed),
        "closed_replaced": sum(row.get("status") == "closed_replaced" for row in closed),
        "awaiting_official_settlement": sum(
            bool(row.get("filled_at_utc"))
            and isinstance(row.get("exit_lanes"), dict)
            and isinstance(row["exit_lanes"].get("hold"), dict)
            and row["exit_lanes"]["hold"].get("status") == "OFFICIAL_PENDING"
            for row in orders
        ),
        "expired_without_fill": sum(row.get("status") == "expired_not_proven_filled" for row in orders),
        "fallback_waiting": sum(row.get("status") == "fallback_waiting_fresh_book" for row in orders),
        "fallback_rejected_slippage": sum(row.get("status") == "fallback_rejected_slippage" for row in orders),
        "realized_pnl_usd": round(sum(float(row.get("realized_pnl_usd") or 0.0) for row in closed), 6),
        "exit_lane_results": lane_results,
    }


def official_closeout_report(orders: list[dict[str, Any]], generated: datetime) -> dict[str, Any]:
    """Render only officially settled compact-paper results.

    This is deliberately separate from the live order state: a market graph,
    a provisional temperature, or a TP exit never masquerades as an official
    result.  Missing entry evidence stays visible instead of being inferred.
    """
    rows: list[dict[str, Any]] = []
    for order in orders:
        if order.get("status") != "closed_official" or order.get("official_settlement_confirmed") is not True:
            continue
        passport = order.get("decision_weather_passport") if isinstance(order.get("decision_weather_passport"), dict) else {}
        ladder = passport.get("adjacent_ladder") if isinstance(passport.get("adjacent_ladder"), dict) else {}
        pnl = float(order.get("realized_pnl_usd") or 0.0)
        rows.append({
            "order_key": order.get("order_key"), "city": order.get("city"), "station": order.get("station"),
            "market_date": order.get("market_date") or order.get("date"), "bucket": order.get("target_bucket"),
            "side": order.get("side"), "token_id": order.get("token_id"),
            "filled_at_utc": order.get("filled_at_utc"), "closed_at_utc": order.get("closed_at_utc"),
            "entry_cash_usd": order.get("entry_cash_usd"), "requested_shares": order.get("requested_shares"),
            "official_settlement_value": order.get("official_settlement_value"), "realized_pnl_usd": round(pnl, 8),
            "result": "win" if pnl > 0 else "loss" if pnl < 0 else "flat",
            "weather_evidence_status": passport.get("weather_evidence_status"),
            "adjacent_ladder_status": ladder.get("status", "not_recorded"),
            "adjacent_ladder_rows": len(ladder.get("buckets") or []) if isinstance(ladder.get("buckets"), list) else 0,
        })
    rows.sort(key=lambda row: (str(row.get("closed_at_utc") or ""), str(row.get("order_key") or "")))
    return {
        "schema_version": "compact_portfolio_official_closeout_report_v1",
        "generated_at_utc": generated.isoformat(),
        "paper_only": True,
        "official_results_only": True,
        "note_ru": "В отчёте только исходы, подтверждённые официальным закрытием рынка; быстрые выходы учитываются отдельно.",
        "summary": {
            "officially_closed": len(rows),
            "wins": sum(row["result"] == "win" for row in rows),
            "losses": sum(row["result"] == "loss" for row in rows),
            "net_pnl_usd": round(sum(float(row["realized_pnl_usd"]) for row in rows), 8),
            "with_adjacent_ladder": sum(row["adjacent_ladder_status"] == "captured" for row in rows),
        },
        "closeouts": rows,
    }


def official_settlements(outputs: Path) -> dict[str, tuple[float, str | None]]:
    return token_settlements(outputs)


def close_officially_settled_orders(
    orders: list[dict[str, Any]],
    settlements: dict[str, tuple[float, str | None]],
) -> None:
    for order in orders:
        if not order.get("filled_at_utc"):
            continue
        settlement = settlements.get(str(order.get("token_id") or ""))
        if settlement is None:
            continue
        final_value, closed_at = settlement
        shares = float(order.get("requested_shares") or 0.0)
        entry_cash = float(order.get("entry_cash_usd") or order.get("stake_usd") or 0.0)
        hold_pnl = round(shares * final_value - entry_cash, 8)
        lanes = ensure_exit_lanes(order)
        hold = lanes.get("hold")
        if isinstance(hold, dict) and hold.get("status") == "OFFICIAL_PENDING":
            hold.update({
                "status": "CLOSED_OFFICIAL",
                "closed_at_utc": closed_at,
                "official_settlement_value": final_value,
                "realized_pnl_usd": hold_pnl,
            })
        order["official_settlement_value"] = final_value
        order["official_settlement_confirmed"] = True
        order["official_settlement_at_utc"] = closed_at
        if order.get("status") in {"filled", "awaiting_official_settlement"}:
            order.update({
                "status": "closed_official",
                "closed_at_utc": closed_at,
                "realized_pnl_usd": hold_pnl,
            })


def city_has_active_exposure(orders: list[dict[str, Any]], city: object) -> bool:
    return any(
        row.get("city") == city
        and row.get("status") in ACTIVE_EXPOSURE_STATUSES
        for row in orders
    )


def order_market_date(order: dict[str, Any]) -> str:
    return str(order.get("market_date") or order.get("date") or "")


def active_city_orders(
    orders: list[dict[str, Any]],
    city: object,
) -> list[dict[str, Any]]:
    return [
        row for row in orders
        if row.get("city") == city and row.get("status") in ACTIVE_EXPOSURE_STATUSES
    ]


def release_prior_market_date(
    orders: list[dict[str, Any]],
    candidate: dict[str, Any],
    generated: datetime,
) -> None:
    candidate_date = str(candidate.get("date") or "")
    for order in active_city_orders(orders, candidate.get("city")):
        prior_date = order_market_date(order)
        if not prior_date or not candidate_date or prior_date >= candidate_date:
            continue
        if order.get("status") == "filled":
            order.update({
                "status": "awaiting_official_settlement",
                "active_market_exposure": False,
                "released_at_utc": generated.isoformat(),
                "release_reason": "prior_market_date_no_longer_blocks_new_city_date",
            })
        else:
            order.update({
                "status": "expired_not_proven_filled",
                "expired_at_utc": generated.isoformat(),
                "release_reason": "unfilled_prior_market_date_expired",
            })


def calculated_replacement_order(
    old_order: dict[str, Any],
    candidate: dict[str, Any],
    old_book: dict[str, Any] | None,
    new_book: dict[str, Any],
    generated: datetime,
    outputs: Path,
    book_paths: list[Path],
) -> dict[str, Any] | None:
    if old_order.get("status") != "filled" or not isinstance(old_book, dict):
        return None
    if str(old_order.get("token_id") or "") == str(candidate.get("token_id") or ""):
        return None
    old_captured = parse_time(old_book.get("captured_at_utc"))
    if (
        old_captured is None
        or not 0 <= (generated - old_captured).total_seconds() <= MAX_REPLACEMENT_BOOK_AGE_SECONDS
    ):
        return None
    physical_rearm = candidate.get("selector_decision") == "selected_after_physical_wu_rearm"
    old_score = old_order.get("selector_score")
    new_score = candidate.get("selector_score")
    score_improved = (
        old_score is not None
        and new_score is not None
        and float(new_score) >= float(old_score) + 5.0
    )
    if not (physical_rearm or score_improved):
        return None
    old_fill = sell_fill(old_book, float(old_order.get("requested_shares") or 0.0))
    if not old_fill.get("fully_filled"):
        return None
    policies = place_orders(candidate, new_book, generated)
    immediate = next((row for row in policies if row.get("policy") == "immediate_market"), None)
    if immediate is None:
        return None
    entry_cash = float(old_order.get("entry_cash_usd") or old_order.get("stake_usd") or 0.0)
    replacement_pnl = round(float(old_fill["net_proceeds_usd"]) - entry_cash, 8)
    old_order.update({
        "status": "closed_replaced",
        "closed_at_utc": generated.isoformat(),
        "realized_pnl_usd": replacement_pnl,
        "replacement_exit_fill": old_fill,
        "replaced_by_candidate_key": candidate.get("candidate_key"),
        "replacement_reason": (
            "physical_wu_rearm" if physical_rearm else "higher_pre_entry_selector_score"
        ),
    })
    ensure_exit_lanes(old_order)
    decorated = decorate_order(
        immediate,
        candidate,
        new_book,
        generated,
        outputs,
        book_paths,
        immediate_baseline=immediate,
    )
    decorated.update({
        "policy": "calculated_replacement_immediate_market",
        "replacement_of_candidate_key": old_order.get("candidate_key"),
        "replacement_old_exit_pnl_usd": replacement_pnl,
        "replacement_old_exit_fill": old_fill,
        "replacement_new_entry_cash_usd": immediate.get("entry_cash_usd"),
        "replacement_economics_proven": True,
    })
    return decorated


def neighbor_ladder(paths: list[Path], anchor: dict[str, Any]) -> list[dict[str, Any]]:
    """Read only the recent tail and retain peers from the same book cycle.

    The resulting rows are audit evidence only. Missing peers remain explicit
    rather than being reconstructed from later prices.
    """
    captured = parse_time(anchor.get("captured_at_utc"))
    station = str(anchor.get("icao") or "").upper()
    local_date = str(anchor.get("local_date") or "")
    condition_id = str(anchor.get("condition_id") or "")
    event_slug = str(anchor.get("event_slug") or "")
    if captured is None or not station or not local_date or not (condition_id or event_slug):
        return []
    rows: list[dict[str, Any]] = []
    for path in paths:
        if not path.exists():
            continue
        start = max(0, path.stat().st_size - NEIGHBOR_CAPTURE_TAIL_BYTES)
        batch, _ = read_appended(path, start)
        for raw in batch:
            row_time = parse_time(raw.get("captured_at_utc"))
            if row_time is None or abs((row_time - captured).total_seconds()) > NEIGHBOR_CAPTURE_WINDOW_SECONDS:
                continue
            if str(raw.get("icao") or "").upper() != station or str(raw.get("local_date") or "") != local_date:
                continue
            same_event = (
                condition_id and str(raw.get("condition_id") or "") == condition_id
            ) or (event_slug and str(raw.get("event_slug") or "") == event_slug)
            if not same_event:
                continue
            clean = normalized_book(raw)
            rows.append({
                "bucket_label": clean.get("bucket_label"), "bucket_c": clean.get("bucket_c"),
                "side": clean.get("side"), "native_unit": clean.get("market_unit"),
                "bid": clean.get("best_bid"), "ask": clean.get("best_ask"),
                "bid_depth": sum(float(level.get("size") or 0) for level in clean.get("bids_top") or []),
                "ask_depth": sum(float(level.get("size") or 0) for level in clean.get("asks_top") or []),
                "captured_at_utc": clean.get("captured_at_utc"), "token_id": clean.get("token_id"),
            })
    return sorted(rows, key=lambda row: (str(row.get("bucket_label") or ""), str(row.get("side") or ""), str(row.get("token_id") or "")))


def run(outputs: Path, generated: datetime) -> dict[str, Any]:
    source_path = outputs / SOURCE_NAME
    if not source_path.exists():
        raise SystemExit(f"missing selector: {source_path}")
    selector = json.loads(source_path.read_text(encoding="utf-8"))
    candidates = active_candidates(selector, generated)

    state_path = outputs / STATE_NAME
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {
            "schema_version": "compact_portfolio_execution_shadow_state_v1",
            "started_at_utc": generated.isoformat(), "cursors": {}, "latest_books": {}, "orders": [],
        }
    if state.get("exit_contract_version") != EXIT_CONTRACT_VERSION:
        state["exit_contract_version"] = EXIT_CONTRACT_VERSION
        state["exit_contract_started_at_utc"] = generated.isoformat()
    exit_contract_started = state["exit_contract_started_at_utc"]
    orders = state.setdefault("orders", [])
    for order in orders:
        quarantine_unreconstructable_legacy_lanes(order, exit_contract_started)
    relevant = {str(row["token_id"]) for row in candidates}
    relevant.update(
        str(row.get("token_id"))
        for row in orders
        if row.get("status") in ACTIVE_EXPOSURE_STATUSES
        or needs_exit_lane_observation(row)
    )

    paths = []
    appended = []
    for day in sorted({generated.date(), (generated - timedelta(days=1)).date()}):
        path = outputs / BOOK_DIR_NAME / f"books_{day.isoformat()}.jsonl"
        if not path.exists():
            continue
        paths.append(path)
        if not relevant:
            state.setdefault("cursors", {})[str(path)] = path.stat().st_size
            continue
        offset = int(state.setdefault("cursors", {}).get(str(path), 0) or 0)
        rows, new_offset = read_appended(path, offset)
        state["cursors"][str(path)] = new_offset
        for row in rows:
            token = str(row.get("token_id") or "")
            if token in relevant:
                clean = normalized_book(row)
                state.setdefault("latest_books", {})[token] = clean
                appended.append(clean)

    missing = relevant.difference(state.get("latest_books", {}))
    for path in paths:
        if not missing:
            break
        rows, _ = read_appended(
            path,
            0,
            bootstrap_bytes=MISSING_BOOK_BOOTSTRAP_BYTES,
        )
        for row in rows:
            token = str(row.get("token_id") or "")
            if token in missing:
                clean = normalized_book(row)
                state.setdefault("latest_books", {})[token] = clean
                appended.append(clean)

    appended.sort(key=lambda row: parse_time(row.get("captured_at_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    by_token: dict[str, list[dict[str, Any]]] = {}
    for row in appended:
        by_token.setdefault(str(row.get("token_id")), []).append(row)
    for order in orders:
        for row in by_token.get(str(order.get("token_id")), []):
            update_compact_order(order, row)
    expire_orders(orders, generated)
    close_officially_settled_orders(orders, official_settlements(outputs))

    existing = {str(row.get("candidate_key")) for row in orders}
    for candidate in candidates:
        if candidate["candidate_key"] in existing:
            continue
        release_prior_market_date(orders, candidate, generated)
        book = state.get("latest_books", {}).get(candidate["token_id"])
        if not isinstance(book, dict):
            continue
        active = active_city_orders(orders, candidate.get("city"))
        if active:
            replacement = calculated_replacement_order(
                active[0],
                candidate,
                state.get("latest_books", {}).get(str(active[0].get("token_id") or "")),
                book,
                generated,
                outputs,
                paths,
            )
            if replacement is not None:
                orders.append(replacement)
                existing.add(candidate["candidate_key"])
            continue
        order = hybrid_order(candidate, book, generated, outputs, paths)
        if order is not None:
            orders.append(order)
            existing.add(candidate["candidate_key"])

    state["updated_at_utc"] = generated.isoformat()
    summary = execution_metrics(orders)
    clean_exit_contract_orders = [
        order for order in orders
        if (
            parse_time(order.get("filled_at_utc")) is not None
            and parse_time(order.get("filled_at_utc")) >= parse_time(exit_contract_started)
        )
    ]
    summary.update({
        "exit_contract_version": EXIT_CONTRACT_VERSION,
        "clean_exit_contract_cohort_started_at_utc": exit_contract_started,
        "clean_exit_contract_cohort_filled": len(clean_exit_contract_orders),
        "clean_exit_contract_awaiting_official_settlement": execution_metrics(
            clean_exit_contract_orders
        )["awaiting_official_settlement"],
        "clean_exit_contract_lane_results": execution_metrics(clean_exit_contract_orders)[
            "exit_lane_results"
        ],
        "legacy_comparison_warning_ru": (
            "Старые способы выхода сохранены только для истории. "
            "Честное сравнение +25%, +50%, +90% и удержания начинается "
            "с clean_exit_contract_cohort_started_at_utc."
        ),
    })
    report = {
        "schema_version": "compact_portfolio_execution_shadow_v1",
        "generated_at_utc": generated.isoformat(),
        "name_ru": "Исполнение одной лучшей бумажной сделки на город",
        "policy": (
            "short limit first; after 120 seconds controlled market fallback capped at 25%; "
            "+25%, +50%, +90% and official hold exits are recorded independently "
            "from real full-depth bids"
        ),
        "summary": summary,
        "orders": orders,
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
        "risk_permission": False,
        "telegram_sent": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    atomic_json(state_path, state)
    atomic_json(outputs / REPORT_NAME, report)
    atomic_json(outputs / CLOSEOUT_REPORT_NAME, official_closeout_report(orders, generated))
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else utc_now()
    if generated is None:
        raise SystemExit("invalid --now")
    report = run(args.outputs, generated)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
