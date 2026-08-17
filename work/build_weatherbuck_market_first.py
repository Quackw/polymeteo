#!/usr/bin/env python3
"""Independent market-first WeatherBuck paper cohort.

The market defines a contiguous 3-4 bucket corridor first. Weather models are
then allowed to rank candidates inside that corridor, but cannot move the
trade to an unrelated bucket. This module deliberately writes separate state
and reports so the original WeatherBuck remains an unchanged control cohort.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import build_weatherbuck as base


OUT = base.OUT
STATE_FILENAME = "weatherbuck_market_first_state.json"
REPORT_FILENAME = "WEATHERBUCK_MARKET_FIRST.json"
JOURNAL_FILENAME = "weatherbuck_market_first_journal.jsonl"
STAKE_PER_LEG_USD = 1.0
MAX_LEGS = 3
MIN_CORRIDOR_SIZE = 3
MAX_CORRIDOR_SIZE = 4
NARROW_CORRIDOR_COVERAGE = 0.75
EXTREME_MODEL_PROBABILITY = 0.01
FAST_TAIL_BYTES = 32 * 1024 * 1024
LATEST_BOOK_SNAPSHOT = "temperature_ladder_books/latest.json"


def _json_copy(value: Any) -> Any:
    return json.loads(json.dumps(value))


def recent_complete_rows(path: Path, max_bytes: int) -> list[dict[str, Any]]:
    """Read a small recent window and discard a possibly truncated first capture.

    The ladder journal is appended in capture groups.  A byte-tail can begin in
    the middle of a group, so the first minute/station/date group must not be
    allowed to create an apparently complete market corridor.
    """
    rows = list(base.read_jsonl(path, max_bytes) or [])
    try:
        truncated = path.stat().st_size > max_bytes
    except FileNotFoundError:
        return []
    if not truncated or not rows:
        return rows
    first_key = base.minute_key(rows[0])
    return [row for row in rows if base.minute_key(row) != first_key]


def latest_complete_rows(outputs: Path, fallback_journal: Path) -> list[dict[str, Any]]:
    """Prefer the capture service's complete atomic generation."""
    snapshot = base.read_json(outputs / LATEST_BOOK_SNAPSHOT)
    rows = snapshot.get("rows") if isinstance(snapshot, dict) else None
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    return recent_complete_rows(fallback_journal, FAST_TAIL_BYTES)


def _visible_depth_shares(levels: Any) -> float | None:
    if not isinstance(levels, list):
        return None
    total = 0.0
    seen = False
    for level in levels:
        if not isinstance(level, dict):
            continue
        size = base.fnum(level.get("size"))
        if size is None:
            continue
        total += size
        seen = True
    return round(total, 8) if seen else None


def entry_execution_passport(row: dict[str, Any], entry: float, shares: float) -> dict[str, Any]:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    best_bid = base.fnum(row.get("best_bid"))
    best_ask = base.fnum(row.get("best_ask"))
    spread = base.fnum(row.get("spread"))
    if spread is None and best_bid is not None and best_ask is not None:
        spread = best_ask - best_bid
    return {
        "captured_at_utc": row.get("captured_at_utc"),
        "book_hash": row.get("book_hash"),
        "best_ask": best_ask,
        "entry_avg_ask": entry,
        "best_bid": best_bid,
        "spread": spread,
        "ask_depth_shares": _visible_depth_shares(row.get("asks_top")),
        "bid_depth_shares": _visible_depth_shares(row.get("bids_top")),
        "ask_depth_usd": base.fnum(row.get("ask_depth_usd")),
        "bid_depth_usd": base.fnum(row.get("bid_depth_usd")),
        "asks_top": _json_copy(row.get("asks_top") or []),
        "bids_top": _json_copy(row.get("bids_top") or []),
        "requested_shares": shares,
        "fill_1usd": _json_copy(fill),
        "fully_filled": fill.get("fully_filled") is True,
        "min_tick": base.fnum(row.get("min_tick")),
        "order_min_size": base.fnum(row.get("order_min_size")),
        "proof": "captured_order_book_and_sequential_1usd_fill",
    }


def companion_outcome_row(
    snapshot: list[dict[str, Any]],
    reference: dict[str, Any],
    side: str,
) -> dict[str, Any] | None:
    condition_id = str(reference.get("condition_id") or "")
    for row in snapshot:
        if (
            str(row.get("condition_id") or "") == condition_id
            and str(row.get("side") or row.get("outcome") or "").upper() == side.upper()
        ):
            return row
    return None


def control_leg_from_row(row: dict[str, Any] | None, *, rank: int) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    entry = base.fnum(fill.get("avg_price"))
    shares = base.fnum(fill.get("shares_filled") or fill.get("shares"))
    if entry is None or shares is None or fill.get("fully_filled") is not True:
        return None
    low, high = base.band(row) or (None, None)
    return {
        "rank": rank,
        "side": str(row.get("side") or row.get("outcome") or "").upper(),
        "bucket": row.get("bucket_label"),
        "condition_id": row.get("condition_id"),
        "token_id": str(row.get("token_id") or ""),
        "interval_low_c": low,
        "interval_high_c": high,
        "entry_avg_ask": entry,
        "entry_bid": base.fnum(row.get("best_bid")),
        "shares": shares,
        "entry_taker_fee_usd": base.taker_fee(shares, entry),
        "entry_execution_passport": entry_execution_passport(row, entry, shares),
        "status": "PAPER_CONTROL_ONLY",
    }


def _market_items(snapshot: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return ordered YES buckets with a usable market probability."""
    items: list[dict[str, Any]] = []
    for row in snapshot:
        side = str(row.get("outcome") or row.get("side") or "").upper()
        if side != "YES" or base.dimensional_blocker(row):
            continue
        interval = base.band(row)
        mark = base.market_mark(row)
        if interval is None or mark is None or mark < 0:
            continue
        items.append({
            "row": row,
            "low": interval[0],
            "high": interval[1],
            "center_c": base.band_center(row),
            "market_probability": float(mark),
        })
    return sorted(items, key=base.band_order)


def market_corridor(snapshot: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Choose the strongest contiguous market corridor before reading models."""
    items = _market_items(snapshot)
    if len(items) < MIN_CORRIDOR_SIZE:
        return [], {"reason": "fewer_than_three_market_buckets"}
    total = sum(float(item["market_probability"]) for item in items)
    if total <= 0:
        return [], {"reason": "zero_market_probability_mass"}

    def best_window(size: int) -> tuple[list[dict[str, Any]], float]:
        windows = [items[index:index + size] for index in range(len(items) - size + 1)]
        best = max(windows, key=lambda window: sum(float(item["market_probability"]) for item in window))
        mass = sum(float(item["market_probability"]) for item in best)
        return best, mass / total

    narrow, narrow_coverage = best_window(MIN_CORRIDOR_SIZE)
    if narrow_coverage >= NARROW_CORRIDOR_COVERAGE or len(items) == MIN_CORRIDOR_SIZE:
        selected, coverage = narrow, narrow_coverage
    else:
        selected, coverage = best_window(min(MAX_CORRIDOR_SIZE, len(items)))
    return selected, {
        "reason": "maximum_contiguous_market_mass",
        "coverage": round(coverage, 6),
        "total_market_mass": round(total, 6),
        "size": len(selected),
    }


def choose(snapshot: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """Open at most three $1 paper legs inside the market-defined corridor."""
    if not snapshot:
        return None, ["empty_snapshot"]
    blockers = sorted({base.dimensional_blocker(row) for row in snapshot if base.dimensional_blocker(row)})
    if blockers:
        return None, blockers

    # Contract: this must happen before model_snapshot is consulted.
    corridor, corridor_meta = market_corridor(snapshot)
    if not corridor:
        return None, [str(corridor_meta.get("reason") or "no_market_corridor")]

    reference = corridor[0]["row"]
    snapshot_at = base.parse_time(reference.get("captured_at_utc"))
    values, model_center, model_spread, model_details = base.model_snapshot(reference)
    if len(values) < 2 or model_center is None:
        return None, ["fewer_than_two_fresh_models_after_market_corridor"]
    if model_spread is None or model_spread > base.MAX_MODEL_SPREAD_C:
        return None, ["model_spread_above_4c_after_market_corridor"]

    candidates: list[dict[str, Any]] = []
    for item in corridor:
        row = item["row"]
        probability = base.probability(row, values)
        executable, entry, execution_blockers = base.executable(row, snapshot_at)
        features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
        relations = [str((features.get(name) or {}).get("relation") or "") for name in base.MODEL_NAMES]
        against = sum(value == "against" for value in relations)
        extreme_contradiction = probability is not None and probability < EXTREME_MODEL_PROBABILITY and against >= 2
        if probability is None or not executable or entry is None or extreme_contradiction:
            continue
        market_probability = float(item["market_probability"])
        candidates.append({
            **item,
            "probability": probability,
            "entry": float(entry),
            "execution_blockers": execution_blockers,
            "score": market_probability * 100.0 + probability * 20.0,
        })
    if not candidates:
        return None, ["market_corridor_not_executable_or_weather_vetoed"]

    selected = sorted(
        candidates,
        key=lambda item: (-float(item["score"]), -float(item["market_probability"]), item["center_c"]),
    )[:MAX_LEGS]
    legs: list[dict[str, Any]] = []
    for rank, item in enumerate(selected, 1):
        row = item["row"]
        entry = float(item["entry"])
        fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
        shares = base.fnum(fill.get("shares_filled") or fill.get("shares")) or STAKE_PER_LEG_USD / entry
        low, high = base.band(row) or (None, None)
        quote_at = base.parse_time(row.get("captured_at_utc"))
        legs.append({
            "rank": rank,
            "side": "YES",
            "bucket": row.get("bucket_label"),
            "condition_id": row.get("condition_id"),
            "token_id": str(row.get("token_id")),
            "interval_low_c": low,
            "interval_high_c": high,
            "entry_avg_ask": entry,
            "entry_bid": base.fnum(row.get("best_bid")),
            "shares": shares,
            "entry_quote_at_utc": row.get("captured_at_utc"),
            "entry_quote_age_minutes": round((snapshot_at - quote_at).total_seconds() / 60.0, 3)
            if snapshot_at and quote_at else None,
            "entry_taker_fee_usd": base.taker_fee(shares, entry),
            "entry_market_probability": round(float(item["market_probability"]), 6),
            "entry_model_probability": round(float(item["probability"]), 6),
            "entry_model_edge": round(float(item["probability"]) - float(item["market_probability"]), 6),
            "selection_score": round(float(item["score"]), 4),
            "entry_execution_passport": entry_execution_passport(row, entry, shares),
            "entry_weather_snapshot": _json_copy(
                row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
            ),
            "entry_model_features": _json_copy(
                row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
            ),
            "cheap_opportunity": entry <= base.CHEAP_PRICE,
            "selection_reason": "MARKET_CORRIDOR_WEATHER_RANKED",
            "status": "OPEN",
            "invalid_streak": 0,
            "event_url": row.get("event_url"),
        })

    station = str(reference.get("icao") or "")
    date = str(reference.get("local_date") or "")
    for leg in legs:
        leg["exposure_key"] = f"{date}|{station}|{leg['token_id']}|YES"
        leg["trace_id"] = f"weatherbuck-market-first|{date}|{station}|{leg['token_id']}"
    entry_fees = sum(float(leg["entry_taker_fee_usd"]) for leg in legs)
    # Preserve the executable NO companion for every retained YES basket, not
    # just for the market leader.  The next layer needs this to compare the
    # observed current basket with its actual complement.  Missing companions
    # are kept as missing evidence; they never turn into a made-up price.
    no_control_legs_by_yes_token: dict[str, dict[str, Any]] = {}
    for rank, item in enumerate(selected, 1):
        yes_token = str(item["row"].get("token_id") or "")
        no_leg = control_leg_from_row(
            companion_outcome_row(snapshot, item["row"], "NO"),
            rank=rank,
        )
        if yes_token and no_leg is not None:
            no_control_legs_by_yes_token[yes_token] = no_leg
    leader_no_control_leg = no_control_legs_by_yes_token.get(
        str(legs[0].get("token_id") or "")
    ) if legs else None
    return {
        "schema_version": "weatherbuck_market_first_case_v1",
        "case_key": f"{station}|{date}",
        "station": station,
        "city": reference.get("city"),
        "date": date,
        "opened_at_utc": snapshot_at.isoformat() if snapshot_at else reference.get("captured_at_utc"),
        "event_url": reference.get("event_url"),
        "market_corridor": [item["row"].get("bucket_label") for item in corridor],
        "market_corridor_meta": corridor_meta,
        "model_values_c": values,
        "model_center_c": model_center,
        "model_spread_c": model_spread,
        "model_snapshot": model_details,
        "model_set": list(base.MODEL_NAMES),
        "research_cohort": "MARKET_FIRST_WEATHER_RANKED",
        "source_role_contract": {
            "market": "defines the contiguous 3-4 bucket search corridor first",
            "forecast": "ranks or vetoes buckets only inside the market corridor",
            "operational_observation": "manages and invalidates positions nearer resolution",
            "settlement": "official market-named source closes and scores the case only",
            "roles_must_not_override_each_other": True,
        },
        "legs": legs,
        "leader_no_control_leg": leader_no_control_leg,
        "no_control_legs_by_yes_token": no_control_legs_by_yes_token,
        "entry_cash_usd": len(legs) * STAKE_PER_LEG_USD,
        "entry_taker_fees_usd": entry_fees,
        "entry_total_cost_usd": len(legs) * STAKE_PER_LEG_USD + entry_fees,
        "status": "OPEN",
        "depth_observations": 0,
        "telegram_sent": False,
        "live_order_allowed": False,
    }, []


def build(
    rows: Iterable[dict[str, Any]],
    dates: set[str],
    prior: dict[str, Any],
    *,
    initialize_latest: bool = False,
    closed_market_keys: set[str] | None = None,
    allow_new_entries: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    closed_market_keys = closed_market_keys or set()
    cases = prior.get("cases", {}) if prior.get("schema_version") == "weatherbuck_market_first_state_v1" else {}
    started_at = str(prior.get("research_started_at_utc") or datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    prospective_cutoff = datetime.fromisoformat(started_at.replace("Z", "+00:00")) - timedelta(minutes=5)
    opened: list[dict[str, Any]] = []
    screen: Counter = Counter()
    stream: Iterable[list[dict[str, Any]]] = base.reconstructed_snapshots(rows)
    if initialize_latest:
        latest: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for snapshot in stream:
            if snapshot:
                latest[(str(snapshot[0].get("icao") or ""), str(snapshot[0].get("local_date") or ""))] = snapshot
        stream = latest.values()
    for snapshot in stream:
        if not snapshot:
            continue
        date = str(snapshot[0].get("local_date") or "")
        if date not in dates:
            continue
        key = f"{snapshot[0].get('icao')}|{date}"
        if key not in cases:
            if not allow_new_entries:
                screen["closeout_only_new_entry_blocked"] += 1
                continue
            if key in closed_market_keys:
                screen["official_market_already_closed"] += 1
                continue
            case, blockers = choose(snapshot)
            if case is None:
                screen.update(blockers)
                continue
            opened_at = datetime.fromisoformat(str(case["opened_at_utc"]).replace("Z", "+00:00"))
            if not initialize_latest and opened_at < prospective_cutoff:
                screen["historical_snapshot_not_prospective"] += 1
                continue
            case["cohort_mode"] = "PROSPECTIVE"
            cases[key] = case
            opened.append(json.loads(json.dumps(case)))
        base.update_case(cases[key], snapshot)
    return {
        "schema_version": "weatherbuck_market_first_state_v1",
        "research_started_at_utc": started_at,
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cases": cases,
    }, opened, screen


def report(state: dict[str, Any], dates: set[str], opened: list[dict[str, Any]], screen: Counter) -> dict[str, Any]:
    rows = sorted(
        (case for case in state["cases"].values() if str(case.get("date")) in dates),
        key=lambda case: (str(case.get("date")), str(case.get("city"))),
    )
    settled = [case for case in rows if case.get("settlement_status") == "SETTLED"]
    open_with_mark = [
        case for case in rows
        if case.get("settlement_status") != "SETTLED" and base.fnum(case.get("dynamic_mark_pnl_usd")) is not None
    ]
    return {
        "summary": {
            "schema_version": "weatherbuck_market_first_summary_v1",
            "generated_at_utc": state["updated_at_utc"],
            "dates": sorted(dates),
            "cases": len(rows),
            "opened_this_run": len(opened),
            "legs": sum(len(case.get("legs", [])) for case in rows),
            "cash_staked_usd": round(sum(float(case.get("entry_cash_usd") or 0.0) for case in rows), 2),
            "settled_cases": len(settled),
            "settled_dynamic_pnl_usd": round(sum(base.settled_dynamic_pnl(case) or 0.0 for case in settled), 6),
            "hold_settlement_pnl_usd": round(sum(float(case.get("hold_settlement_pnl_usd") or 0.0) for case in settled), 6),
            "open_liquidation_mark_pnl_usd": round(
                sum(float(case.get("dynamic_mark_pnl_usd") or 0.0) for case in open_with_mark), 6
            ),
            "screen_reasons": dict(screen.most_common()),
            "policy": "market first: contiguous 3-4 bucket corridor; weather ranks up to three $1 paper legs; maximum $3 per city",
            "safety": "independent paper research only; no Telegram, arbiter, live, risk, or order changes",
        },
        "cumulative": base.cumulative_summary(state),
        "rows": rows,
    }


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    base.atomic_json(out / STATE_FILENAME, state)
    base.atomic_json(out / REPORT_FILENAME, payload)
    base.atomic_json(out / "WEATHERBUCK_MARKET_FIRST_CUMULATIVE.json", payload["cumulative"])
    if opened:
        with (out / JOURNAL_FILENAME).open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    flat = [{
        "date": case.get("date"),
        "city": case.get("city"),
        "station": case.get("station"),
        "market_corridor": "/".join(str(value) for value in case.get("market_corridor", [])),
        "buckets": "/".join(str(leg.get("bucket")) for leg in case.get("legs", [])),
        "entry_prices": "/".join(str(leg.get("entry_avg_ask")) for leg in case.get("legs", [])),
        "cash_staked_usd": case.get("entry_cash_usd"),
        "status": case.get("status"),
        "settled_dynamic_pnl_usd": base.settled_dynamic_pnl(case),
        "open_liquidation_mark_pnl_usd": case.get("dynamic_mark_pnl_usd"),
    } for case in payload["rows"]]
    fields = list(flat[0]) if flat else ["city"]
    csv_path = out / "WEATHERBUCK_MARKET_FIRST.csv"
    incoming = csv_path.with_name(csv_path.name + ".incoming")
    with incoming.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(flat)
    os.replace(incoming, csv_path)
    summary = payload["summary"]
    cumulative = payload["cumulative"]
    lines = [
        "# WeatherBuck Market-First",
        "",
        "## Накопительный результат",
        "",
        f"- случаев: `{cumulative['cases']}`",
        f"- официально закрыто: `{cumulative['settled_cases']}`",
        f"- побед / поражений: `{cumulative['wins']} / {cumulative['losses']}`",
        f"- результат после расходов: `${cumulative['dynamic_pnl_usd']}`",
        f"- удержание до официального исхода: `${cumulative['hold_to_settlement_pnl_usd']}`",
        "",
        "## Текущее окно",
        "",
        f"- cases: `{summary['cases']}`",
        f"- legs: `{summary['legs']}`",
        f"- cash staked: `${summary['cash_staked_usd']}`",
        f"- policy: `{summary['policy']}`",
        f"- safety: `{summary['safety']}`",
        "",
        "| City/date | Market corridor | Bought | Prices | Cash | Status |",
        "|---|---|---|---|---:|---|",
    ]
    for row in flat:
        lines.append(
            f"| {row['city']} {row['date']} | {row['market_corridor']} | {row['buckets']} | "
            f"{row['entry_prices']} | {row['cash_staked_usd']} | {row['status']} |"
        )
    base.atomic_text(out / "WEATHERBUCK_MARKET_FIRST.md", "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--full-history", action="store_true")
    # Kept for the systemd paper-observation service.  The market-first layer
    # is paper-only in either mode; accepting the legacy switch prevents a
    # harmless service-file mismatch from stopping fresh book collection.
    parser.add_argument("--control-observation", action="store_true")
    parser.add_argument(
        "--closeout-only",
        action="store_true",
        help="update and settle existing paper cases without opening new ones",
    )
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    dates = set(args.dates or [(today + timedelta(days=offset)).isoformat() for offset in (0, 1, 2)])
    if args.full_history:
        journal_days = sorted({today - timedelta(days=1), today, today + timedelta(days=1)})
        rows = (
            row
            for day in journal_days
            for row in (
                base.read_jsonl(
                    args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl",
                    None,
                ) or []
            )
        )
    else:
        rows = iter(
            latest_complete_rows(
                args.outputs,
                args.outputs
                / "temperature_ladder_books"
                / f"books_{today.isoformat()}.jsonl",
            )
        )
    prior = base.read_json(args.outputs / STATE_FILENAME)
    state, opened, screen = build(
        rows,
        dates,
        prior,
        initialize_latest=not bool(prior.get("cases")),
        closed_market_keys=base.confirmed_closed_market_keys(args.outputs, dates),
        allow_new_entries=not args.closeout_only,
    )
    base.apply_settlements(state, args.outputs)
    payload = report(state, dates, opened, screen)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
