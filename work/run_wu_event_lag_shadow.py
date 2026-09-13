#!/usr/bin/env python3
"""React to fresh WU maxima with targeted read-only CLOB snapshots."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb
from work import build_b06_daily_evidence_scorecard as scorecard
from work import build_wu_only_lag_shadow as core
from work import capture_temperature_ladder_books as books
from work.weather_fact_lifecycle import initialize_entry_fact, update_current_fact


OUT = ROOT / "outputs"
DEFAULT_CACHE = Path("/opt/polymeteo_executor/data/polymarket_connection_quote_cache.json")
STATE_NAME = "wu_event_lag_shadow_state.json"
ENTRY_WINDOW_MINUTES = 35
MAX_ENTRY_PRICE = 0.70
MAX_SPREAD = 0.10
TP_RETURN = 0.25
MAX_OBSERVATION_AGE_SEC = 300


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def fact_from_fast(row: dict[str, Any], date: str) -> dict[str, Any] | None:
    if row.get("fetch_status") != "ok" or str(row.get("market_date") or "") != date:
        return None
    if str(row.get("observed_local_date") or "") != date or row.get("market_timing_status") != "open_window":
        return None
    if str(row.get("native_unit") or "").upper() != str(row.get("market_unit") or "").upper():
        return None
    age = core.fnum(row.get("observation_age_sec"))
    if age is None or age > MAX_OBSERVATION_AGE_SEC:
        return None
    maximum = core.fnum(row.get("effective_local_day_max_native"))
    seen = core.parse_time(row.get("effective_local_day_max_first_seen_utc"))
    if maximum is None or seen is None:
        maximum = core.fnum(row.get("local_day_max_native"))
        seen = core.parse_time(row.get("local_day_max_first_seen_utc"))
    station = str(row.get("station") or "").upper()
    if not station or maximum is None or seen is None:
        return None
    observed = core.parse_time(
        row.get("effective_local_day_max_source_observed_at_utc") or row.get("observed_at_utc")
    )
    confirmation_status = str(
        row.get("effective_local_day_max_confirmation_status")
        or (
            "provisional_fast_ahead_of_history"
            if row.get("historical_confirmation_status") == "current_ahead_of_history"
            else "confirmed_by_history"
            if row.get("historical_confirmation_status") in {"aligned", "history_ahead_of_fast_observer"}
            else "provisional_history_missing"
        )
    )
    history_confirmed = confirmation_status == "confirmed_by_history"
    return {
        "fact_key": f"{station}|{date}|WU_FAST_MAX|{maximum:g}",
        "station": station,
        "city": row.get("city"),
        "date": date,
        "wu_max_bucket": maximum,
        "market_unit": row.get("native_unit") or row.get("market_unit"),
        "evidence_available_at_utc": seen.isoformat(),
        "observed_at_utc": None if observed is None else observed.isoformat(),
        "source_to_system_lag_seconds": (
            None if observed is None else max(0, round((seen - observed).total_seconds(), 3))
        ),
        "observation_age_sec": row.get("observation_age_sec"),
        "location_id": row.get("location_id"),
        "station_identity_status": "exact_registry_location_id_query",
        "event_url": row.get("event_url"),
        "source": row.get("effective_local_day_max_source") or "wu_fast_current",
        "fact_status": (
            "confirmed_by_wu_history" if history_confirmed
            else "prospective_provisional_until_history_confirmation"
        ),
        "history_confirmation_status": confirmation_status,
        "history_confirmed": history_confirmed,
        "settlement_confirmed_local_day_max_native": row.get(
            "settlement_confirmed_local_day_max_native"
        ),
        "prospective": True,
    }


def active_facts(fast_state: dict[str, Any], prior: dict[str, Any], date: str, at: datetime) -> dict[str, dict[str, Any]]:
    facts = {
        key: value for key, value in (prior.get("facts") or {}).items()
        if isinstance(value, dict) and str(value.get("date") or "") == date
    }
    for row in fast_state.get("last_cycle") or []:
        if not isinstance(row, dict):
            continue
        fact = fact_from_fast(row, date)
        if fact is not None:
            existing = facts.get(fact["fact_key"])
            if existing:
                original_seen = existing.get("evidence_available_at_utc")
                existing.update(fact)
                existing["evidence_available_at_utc"] = original_seen or fact["evidence_available_at_utc"]
            else:
                facts[fact["fact_key"]] = fact

    # The fast observer rotates through a small hot-city subset. History
    # reconciliation, however, is stored for every station. Use those rows to
    # refresh proof status of facts we already saw, but never create a new fact
    # from a stale station-state row.
    station_rows = fast_state.get("stations") if isinstance(fast_state.get("stations"), dict) else {}
    for fact in facts.values():
        station = str(fact.get("station") or "").upper()
        row = station_rows.get(station)
        if not isinstance(row, dict) or str(row.get("market_date") or "") != date:
            continue
        bucket = core.fnum(fact.get("wu_max_bucket"))
        history_max = core.fnum(
            row.get("settlement_confirmed_local_day_max_native")
            if row.get("settlement_confirmed_local_day_max_native") is not None
            else row.get("historical_wu_max_native")
        )
        fast_max = core.fnum(
            row.get("effective_local_day_max_native")
            if row.get("effective_local_day_max_native") is not None
            else row.get("local_day_max_native")
        )
        if bucket is None:
            continue
        if history_max is not None and history_max >= bucket:
            status = "confirmed_by_history"
            confirmed = True
        elif fast_max is not None and fast_max >= bucket and history_max is not None:
            status = "provisional_fast_ahead_of_history"
            confirmed = False
        else:
            status = "provisional_history_missing"
            confirmed = False
        fact["history_confirmation_status"] = status
        fact["history_confirmed"] = confirmed
        fact["fact_status"] = (
            "confirmed_by_wu_history" if confirmed
            else "prospective_provisional_until_history_confirmation"
        )
        fact["settlement_confirmed_local_day_max_native"] = history_max
    for fact in facts.values():
        seen = core.parse_time(fact.get("evidence_available_at_utc"))
        fact["entry_window_open"] = bool(seen and at <= seen + timedelta(minutes=ENTRY_WINDOW_MINUTES))
    return facts


def target_rows(cache_payload: dict[str, Any], date: str, stations: set[str]) -> list[dict[str, Any]]:
    rows = []
    for row in cache_payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("local_date") or "") != date or str(row.get("icao") or "").upper() not in stations:
            continue
        if not row.get("active") or row.get("closed") or not row.get("accepting_orders") or not row.get("token_id"):
            continue
        rows.append({key: row.get(key) for key in (
            "icao", "city", "local_date", "market_unit", "bucket_c", "bucket_label", "side",
            "token_id", "condition_id", "market_slug", "event_slug", "event_url", "min_tick",
            "order_min_size", "liquidity", "volume",
        )})
    return rows


def buy_candidate(rows: list[dict[str, Any]], stake: float) -> tuple[dict[str, Any], dict[str, Any]] | None:
    eligible = []
    for row in rows:
        fill = row.get("fill_1usd") if stake == 1.0 else arb.buy_fill(row, stake)
        if not isinstance(fill, dict) or not fill.get("fully_filled"):
            continue
        price = core.fnum(fill.get("avg_price"))
        bid, ask = core.fnum(row.get("best_bid")), core.fnum(row.get("best_ask"))
        if price is None or bid is None or ask is None or price <= 0 or price > MAX_ENTRY_PRICE or ask - bid > MAX_SPREAD:
            continue
        eligible.append((price, row, fill))
    if not eligible:
        return None
    _, row, fill = min(eligible, key=lambda item: item[0])
    return row, fill


def book_is_causal(row: dict[str, Any], fact: dict[str, Any]) -> bool:
    captured = core.parse_time(row.get("captured_at_utc"))
    seen = core.parse_time(fact.get("evidence_available_at_utc"))
    return bool(captured and seen and captured >= seen)


def sell_fill(row: dict[str, Any], shares: float) -> dict[str, Any]:
    return books.simulate_sell_to_bids(row.get("bids_top") if isinstance(row.get("bids_top"), list) else [], shares)


def refresh_exit_mark(case: dict[str, Any], row: dict[str, Any] | None, at: datetime) -> None:
    """Retain old evidence explicitly; never carry it as a current liquidation."""
    if case.get("latest_executable_pnl_usd") is not None:
        case["previous_executable_mark"] = {
            "pnl_usd": case["latest_executable_pnl_usd"],
            "book_at_utc": case.get("last_book_at_utc"),
        }
    case["latest_executable_pnl_usd"] = None
    case["mark_checked_at_utc"] = at.isoformat()
    case["mark_status"] = "BOOK_UNAVAILABLE"
    if row is None:
        return
    captured = core.parse_time(row.get("captured_at_utc"))
    opened = core.parse_time(case.get("opened_at_utc"))
    if captured is None or opened is None or captured < opened or not 0 <= (at - captured).total_seconds() <= 120:
        case["mark_status"] = "BOOK_CLOCK_INVALID_OR_STALE"
        return
    shares = core.fnum((case.get("entry_fill") or {}).get("shares"))
    if shares is None or shares <= 0:
        case["mark_status"] = "INVALID_POSITION_SIZE"
        return
    fill = sell_fill(row, shares)
    case["last_book_at_utc"] = row.get("captured_at_utc")
    if not fill.get("fully_filled"):
        case["mark_status"] = "NO_FULL_EXIT_DEPTH"
        return
    price = core.fnum(fill.get("avg_price")) or 0.0
    fee = arb.taker_fee(shares, price)
    pnl = float(fill["proceeds_usd"]) - fee - float(case["entry_total_cash_usd"])
    case.update(mark_status="FULL_DEPTH_PAPER_MARK", latest_executable_pnl_usd=round(pnl, 6))
    if pnl >= float(case.get("stake_usd", 1.0)) * TP_RETURN:
        case.update(status="closed_tp25_depth_proven", tp25_exit_at_utc=row["captured_at_utc"],
                    tp25_exit_fill=fill, tp25_exit_fee_usd=round(fee, 8), realized_pnl_usd=round(pnl, 6))


def evaluate(
    fast_state: dict[str, Any], cache_payload: dict[str, Any], prior: dict[str, Any], date: str,
    fetcher: Callable[[dict[str, Any], float], dict[str, Any]], at: datetime, stake: float = 1.0,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    facts = active_facts(fast_state, prior, date, at)
    cases = {
        key: value for key, value in (prior.get("cases") or {}).items()
        if isinstance(value, dict)
    }
    targets = target_rows(cache_payload, date, {fact["station"] for fact in facts.values()})
    selected: dict[str, dict[str, Any]] = {}
    for fact in facts.values():
        if not fact.get("entry_window_open"):
            continue
        for target in targets:
            if str(target.get("icao") or "").upper() != fact["station"]:
                continue
            if any(core.lane_matches(target, fact, lane) for lane in core.FACT_LANES):
                selected[str(target["token_id"])] = target
    by_token_target = {str(row.get("token_id")): row for row in targets}
    for case in cases.values():
        if case.get("status") == "open" and str(case.get("date") or "") == date:
            token = str(case.get("token_id") or "")
            if token in by_token_target:
                selected[token] = by_token_target[token]
    snapshots = [fetcher(target, 5.0) for target in selected.values()]
    by_token = {
        str(row.get("token_id") or ""): row for row in snapshots
        if row.get("fetch_status") == "ok"
    }
    screening: dict[str, int] = {}
    opened = 0
    for case in cases.values():
        fact = facts.get(str(case.get("fact_key") or ""))
        if fact is None:
            continue
        update_current_fact(case, fact)
        if not case.get("history_confirmed_current"):
            case["trade_thesis_current"] = "provisional_fast_wu_repricing_not_settlement_guaranteed"
        elif not case.get("history_confirmed_at_entry"):
            case["trade_thesis_current"] = "later_history_confirmed_entry_was_provisional"
    for fact_key, fact in facts.items():
        if not fact.get("entry_window_open"):
            screening["fact_entry_window_expired"] = screening.get("fact_entry_window_expired", 0) + 1
            continue
        for lane in core.FACT_LANES:
            case_key = f"{fact_key}|{lane}"
            if case_key in cases:
                continue
            lane_rows = [
                row for row in snapshots
                if str(row.get("icao") or "").upper() == fact["station"]
                and core.lane_matches(row, fact, lane)
                and book_is_causal(row, fact)
            ]
            candidate = buy_candidate(lane_rows, stake)
            if candidate is None:
                screening[f"no_executable_{lane}"] = screening.get(f"no_executable_{lane}", 0) + 1
                continue
            row, fill = candidate
            shares, price = float(fill["shares"]), float(fill["avg_price"])
            fee = arb.taker_fee(shares, price)
            captured = str(row.get("captured_at_utc") or at.replace(microsecond=0).isoformat())
            seen = core.parse_time(fact["evidence_available_at_utc"])
            captured_at = core.parse_time(captured)
            new_case = {
                "schema_version": "wu_event_lag_shadow_v1", "strategy_id": "b06_wu_event_lag",
                "candidate_key": case_key, **fact, "strategy_lane": lane,
                "side": str(row.get("side") or "").upper(), "bucket": row.get("bucket_label"),
                "market_slug": row.get("market_slug"),
                "market_bucket_bounds_native": list(core.market_bucket_bounds(row)),
                "token_id": str(row.get("token_id") or ""), "opened_at_utc": captured,
                "reaction_seconds": (
                    None if seen is None or captured_at is None
                    else max(0, round((captured_at - seen).total_seconds(), 3))
                ),
                "entry_fill": fill, "entry_best_bid": row.get("best_bid"), "entry_best_ask": row.get("best_ask"),
                "entry_spread": row.get("spread"), "entry_book_hash": row.get("book_hash"),
                "entry_taker_fee_usd": round(fee, 8), "entry_total_cash_usd": round(stake + fee, 8),
                "status": "open", "paper_only": True, "telegram_sent": False, "order_sent": False,
                "trade_thesis": (
                    "post_wu_fact_range_repricing_not_final_settlement"
                    if lane == core.LANE_REACHED_US_RANGE_YES
                    else "provisional_fast_wu_repricing_not_settlement_guaranteed"
                    if not fact.get("history_confirmed")
                    else "physically_determined_by_reached_wu_fact"
                ),
                "models_role": "advisory_only_never_block_or_redirect", "stake_usd": stake,
            }
            initialize_entry_fact(
                new_case,
                fact,
                physically_determined_lane=lane != core.LANE_REACHED_US_RANGE_YES,
            )
            new_case["entry_trade_thesis"] = new_case["trade_thesis"]
            new_case["trade_thesis_current"] = new_case["trade_thesis"]
            cases[case_key] = new_case
            opened += 1
    for case in cases.values():
        if case.get("status") != "open" or str(case.get("date") or "") != date:
            continue
        if case.get("strategy_lane") not in core.FACT_LANES:
            continue
        row = by_token.get(str(case.get("token_id") or ""))
        refresh_exit_mark(case, row, now_utc())
    excluded_legacy = [
        case for case in cases.values()
        if str(case.get("date") or "") == date and case.get("strategy_lane") not in core.FACT_LANES
    ]
    rows = sorted(
        (
            case for case in cases.values()
            if str(case.get("date") or "") == date and case.get("strategy_lane") in core.FACT_LANES
        ),
        key=lambda row: str(row.get("opened_at_utc") or ""),
    )
    closed = [row for row in rows if row.get("status") == "closed_tp25_depth_proven"]
    pnl_values = sorted((float(row.get("realized_pnl_usd") or 0) for row in closed), reverse=True)
    open_rows = [row for row in rows if row.get("status") == "open"]
    marks_complete = all(row.get("latest_executable_pnl_usd") is not None for row in open_rows)
    summary = {
        "schema_version": "wu_event_lag_summary_v1", "generated_at_utc": at.replace(microsecond=0).isoformat(),
        "date": date, "prospective_only": True, "stake_usd_per_case": stake,
        "facts": len(facts), "targets_fetched": len(snapshots), "opened_this_run": opened,
        "daily_cases": len(rows), "open": sum(row.get("status") == "open" for row in rows),
        "closed_tp25_depth_proven": len(closed), "realized_pnl_usd": round(sum(pnl_values), 6),
        "realized_pnl_without_best_usd": round(sum(pnl_values[1:]), 6), "screening": screening,
        "excluded_legacy_intermediate_exact_cases": len(excluded_legacy),
        "open_marks_complete": marks_complete,
        "open_capital_usd": round(sum(float(row.get("entry_total_cash_usd") or 0) for row in open_rows), 8),
        "open_mark_pnl_usd": round(sum(row["latest_executable_pnl_usd"] for row in open_rows), 6) if marks_complete else None,
        "accounting_scope": "raw_cases_may_overlap_not_deduplicated_portfolio",
        "telegram_permission": False, "order_permission": False, "live_permission": False,
    }
    all_facts = {
        key: value for key, value in (prior.get("facts") or {}).items()
        if isinstance(value, dict) and str(value.get("date") or "") != date
    }
    all_facts.update(facts)
    state = {"schema_version": "wu_event_lag_state_v1", "updated_at_utc": summary["generated_at_utc"], "facts": all_facts, "cases": cases}
    return state, rows, summary, snapshots


def selected_dates(
    fast: dict[str, Any],
    prior: dict[str, Any],
    explicit_dates: list[str] | None,
    *,
    include_open_history: bool,
) -> set[str]:
    """Choose the dates that need this invocation's market-book refresh.

    The minute observer must react to station days present in the current WU
    cycle. Historical paper cases stay in the durable state, but repeatedly
    fetching and rewriting every old date cannot create a causal exit after
    that market has ended. Operators can still request an explicit historical
    replay, or opt into the legacy open-history sweep for diagnostics.
    """

    dates = {str(value) for value in explicit_dates or [] if value}
    if not dates:
        dates = {
            str(row.get("market_date"))
            for row in fast.get("last_cycle") or []
            if isinstance(row, dict) and row.get("market_date")
        }
    if include_open_history:
        dates.update(
            str(case["date"])
            for case in (prior.get("cases") or {}).values()
            if isinstance(case, dict)
            and case.get("status") == "open"
            and case.get("date")
        )
    return dates


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument(
        "--include-open-history",
        action="store_true",
        help="also refresh books for every historical open paper case",
    )
    args = parser.parse_args()
    fast = read_json(args.outputs / "wu_fast_current_state.json")
    cache = read_json(args.cache)
    prior = read_json(args.outputs / STATE_NAME)
    dates = selected_dates(
        fast,
        prior,
        args.dates,
        include_open_history=args.include_open_history,
    )
    all_summaries = []
    for date in sorted(dates):
        state, rows, summary, snapshots = evaluate(
            fast, cache, prior, date, books.fetch, now_utc(), args.stake_usd
        )
        prior = state
        atomic_json(args.outputs / STATE_NAME, state)
        atomic_json(args.outputs / f"wu_event_lag_shadow_{date}.json", {"summary": summary, "rows": rows})
        append_jsonl(args.outputs / f"wu_event_lag_books_{date}.jsonl", snapshots)
        lines = ["# B06 WU Event Lag", "", "Prospective paper-only WU fact lag.", "",
                 f"- facts: `{summary['facts']}`", f"- cases open/closed: `{summary['open']}/{summary['closed_tp25_depth_proven']}`",
                 f"- PnL on $1 per case: `${summary['realized_pnl_usd']}`", f"- without best: `${summary['realized_pnl_without_best_usd']}`",
                 "- Telegram/orders/live: `false`", "", "## Screening", ""]
        lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(summary["screening"].items()))
        (args.outputs / f"wu_event_lag_shadow_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        evidence = scorecard.build(args.outputs, date)
        scorecard.atomic_json(args.outputs / f"B06_DAILY_EVIDENCE_SCORECARD_{date}.json", evidence)
        (args.outputs / f"B06_DAILY_EVIDENCE_SCORECARD_{date}.md").write_text(
            scorecard.markdown(evidence), encoding="utf-8"
        )
        all_summaries.append(summary)
    print(json.dumps({"dates": sorted(dates), "summaries": all_summaries}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
