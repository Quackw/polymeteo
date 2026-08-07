#!/usr/bin/env python3
"""Independent market-corridor plus model-selection WeatherBuck cohort.

The existing Market-First cohort is intentionally left unchanged as a control.
This cohort uses the same market-first corridor, but it buys only the strongest
model-supported bucket(s) inside that corridor.  It is paper research only.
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
import build_weatherbuck_market_first as market_first


OUT = base.OUT
STATE_FILENAME = "weatherbuck_market_hybrid_state.json"
REPORT_FILENAME = "WEATHERBUCK_MARKET_HYBRID.json"
JOURNAL_FILENAME = "weatherbuck_market_hybrid_journal.jsonl"
STAKE_PER_LEG_USD = 1.0
MAX_LEGS = 3
MIN_CORRIDOR_SIZE = 3
MAX_CORRIDOR_SIZE = 4
NARROW_CORRIDOR_COVERAGE = 0.75
MIN_MODEL_PROBABILITY = 0.08
PRIMARY_MODEL_EDGE_FLOOR = -0.05
ADDITIONAL_MODEL_PROBABILITY = 0.12
ADDITIONAL_MODEL_EDGE = 0.02
# A second leg must be meaningfully supported relative to the best leg.  This
# prevents the market corridor from turning a strong single forecast into a
# blanket purchase of weak neighbouring tails.
ADDITIONAL_RELATIVE_PROBABILITY = 0.75


def _adjacent(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Require real temperature adjacency, not just neighboring list entries."""
    left_high = left.get("high")
    right_low = right.get("low")
    return (
        isinstance(left_high, (int, float))
        and isinstance(right_low, (int, float))
        and abs(float(left_high) - float(right_low)) < 0.001
    )


def market_corridor(snapshot: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Choose a truly adjacent 3-4 bucket market corridor before models."""
    items = market_first._market_items(snapshot)
    if len(items) < MIN_CORRIDOR_SIZE:
        return [], {"reason": "fewer_than_three_market_buckets"}
    total = sum(float(item["market_probability"]) for item in items)
    if total <= 0:
        return [], {"reason": "zero_market_probability_mass"}

    def windows(size: int) -> list[list[dict[str, Any]]]:
        valid: list[list[dict[str, Any]]] = []
        for index in range(len(items) - size + 1):
            window = items[index:index + size]
            if all(_adjacent(window[offset], window[offset + 1]) for offset in range(len(window) - 1)):
                valid.append(window)
        return valid

    def strongest(size: int) -> tuple[list[dict[str, Any]], float]:
        candidates = windows(size)
        if not candidates:
            return [], 0.0
        selected = max(candidates, key=lambda window: sum(float(item["market_probability"]) for item in window))
        mass = sum(float(item["market_probability"]) for item in selected)
        return selected, mass / total

    narrow, narrow_coverage = strongest(MIN_CORRIDOR_SIZE)
    if not narrow:
        return [], {"reason": "no_physically_adjacent_market_corridor"}
    if narrow_coverage >= NARROW_CORRIDOR_COVERAGE:
        selected, coverage = narrow, narrow_coverage
    else:
        wide, wide_coverage = strongest(min(MAX_CORRIDOR_SIZE, len(items)))
        selected, coverage = (wide, wide_coverage) if wide else (narrow, narrow_coverage)
    return selected, {
        "reason": "maximum_physically_adjacent_market_mass",
        "coverage": round(coverage, 6),
        "total_market_mass": round(total, 6),
        "size": len(selected),
    }


def choose(snapshot: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """Market chooses the area; models choose one to three supported legs."""
    if not snapshot:
        return None, ["empty_snapshot"]
    blockers = sorted({base.dimensional_blocker(row) for row in snapshot if base.dimensional_blocker(row)})
    if blockers:
        return None, blockers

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
        market_probability = float(item["market_probability"])
        edge = float(probability) - market_probability if probability is not None else None
        supported = (
            probability is not None
            and executable
            and entry is not None
            and float(probability) >= MIN_MODEL_PROBABILITY
            and edge is not None
            and edge >= PRIMARY_MODEL_EDGE_FLOOR
            and against < 2
        )
        if not supported:
            continue
        candidates.append({
            **item,
            "probability": float(probability),
            "entry": float(entry),
            "execution_blockers": execution_blockers,
            "model_edge": edge,
            "against_models": against,
            "score": float(probability) * 100.0 + max(edge, 0.0) * 50.0,
        })
    if not candidates:
        return None, ["market_corridor_not_model_supported_or_executable"]

    ranked = sorted(
        candidates,
        key=lambda item: (-float(item["score"]), -float(item["probability"]), item["center_c"]),
    )
    selected = [ranked[0]]
    primary_probability = float(selected[0]["probability"])
    for item in ranked[1:]:
        if (
            len(selected) < MAX_LEGS
            and float(item["probability"]) >= ADDITIONAL_MODEL_PROBABILITY
            and float(item["model_edge"]) >= ADDITIONAL_MODEL_EDGE
            and float(item["probability"]) >= primary_probability * ADDITIONAL_RELATIVE_PROBABILITY
        ):
            selected.append(item)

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
            "bucket": row.get("bucket_label"),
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
            "entry_model_edge": round(float(item["model_edge"]), 6),
            "selection_score": round(float(item["score"]), 4),
            "selection_role": "PRIMARY" if rank == 1 else "ADDITIONAL_MODEL_EDGE",
            "selection_reason": "MARKET_CORRIDOR_MODEL_SUPPORTED",
            "cheap_opportunity": entry <= base.CHEAP_PRICE,
            "status": "OPEN",
            "invalid_streak": 0,
            "event_url": row.get("event_url"),
        })

    station = str(reference.get("icao") or "")
    date = str(reference.get("local_date") or "")
    for leg in legs:
        leg["exposure_key"] = f"{date}|{station}|{leg['token_id']}|YES"
        leg["trace_id"] = f"weatherbuck-market-hybrid|{date}|{station}|{leg['token_id']}"
    entry_fees = sum(float(leg["entry_taker_fee_usd"]) for leg in legs)
    return {
        "schema_version": "weatherbuck_market_hybrid_case_v1",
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
        "research_cohort": "MARKET_CORRIDOR_MODEL_SUPPORTED",
        "source_role_contract": {
            "market": "defines a physically adjacent 3-4 bucket search corridor",
            "forecast": "selects only model-supported buckets inside the market corridor",
            "operational_observation": "manages and invalidates positions nearer resolution",
            "settlement": "official market-named source closes and scores the case only",
            "roles_must_not_override_each_other": True,
        },
        "legs": legs,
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
    allow_new_cases: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    closed_market_keys = closed_market_keys or set()
    cases = prior.get("cases", {}) if prior.get("schema_version") == "weatherbuck_market_hybrid_state_v1" else {}
    started_at = str(prior.get("research_started_at_utc") or datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    prospective_cutoff = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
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
            if key in closed_market_keys:
                screen["official_market_already_closed"] += 1
                continue
            case, blockers = choose(snapshot)
            if case is None:
                screen.update(blockers)
                continue
            opened_at = datetime.fromisoformat(str(case["opened_at_utc"]).replace("Z", "+00:00"))
            if opened_at < prospective_cutoff:
                screen["historical_snapshot_not_prospective"] += 1
                continue
            if not allow_new_cases:
                screen["control_observation_candidate"] += 1
                continue
            case["cohort_mode"] = "PROSPECTIVE"
            cases[key] = case
            opened.append(json.loads(json.dumps(case)))
        base.update_case(cases[key], snapshot)
    return {
        "schema_version": "weatherbuck_market_hybrid_state_v1",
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
        if case.get("settlement_status") != "SETTLED"
        and case.get("status") != "DYNAMICALLY_CLOSED"
        and base.fnum(case.get("dynamic_mark_pnl_usd")) is not None
    ]
    early_exits = [case for case in rows if base.early_exit_pnl(case) is not None]
    return {
        "summary": {
            "schema_version": "weatherbuck_market_hybrid_summary_v1",
            "generated_at_utc": state["updated_at_utc"],
            "dates": sorted(dates),
            "cases": len(rows),
            "opened_this_run": len(opened),
            "legs": sum(len(case.get("legs", [])) for case in rows),
            "cash_staked_usd": round(sum(float(case.get("entry_cash_usd") or 0.0) for case in rows), 2),
            "settled_cases": len(settled),
            "settled_dynamic_pnl_usd": round(sum(base.settled_dynamic_pnl(case) or 0.0 for case in settled), 6),
            "early_exit_cases": len(early_exits),
            "early_exit_pnl_usd": round(sum(base.early_exit_pnl(case) or 0.0 for case in early_exits), 6),
            "closed_paper_pnl_usd": round(sum(base.closed_paper_pnl(case) or 0.0 for case in rows if base.closed_paper_pnl(case) is not None), 6),
            "hold_settlement_pnl_usd": round(sum(float(case.get("hold_settlement_pnl_usd") or 0.0) for case in settled), 6),
            "open_liquidation_mark_pnl_usd": round(
                sum(float(case.get("dynamic_mark_pnl_usd") or 0.0) for case in open_with_mark), 6
            ),
            "open_liquidation_mark_is_realized_pnl": False,
            "screen_reasons": dict(screen.most_common()),
            "policy": "market defines a physically adjacent 3-4 bucket corridor; models select only supported buckets; maximum $3 per city",
            "safety": "independent paper research only; no Telegram, arbiter, live, risk, or order changes",
        },
        "cumulative": base.cumulative_summary(state),
        "rows": rows,
    }


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    base.atomic_json(out / STATE_FILENAME, state)
    base.atomic_json(out / REPORT_FILENAME, payload)
    base.atomic_json(out / "WEATHERBUCK_MARKET_HYBRID_CUMULATIVE.json", payload["cumulative"])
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
        "selection_roles": "/".join(str(leg.get("selection_role")) for leg in case.get("legs", [])),
        "entry_prices": "/".join(str(leg.get("entry_avg_ask")) for leg in case.get("legs", [])),
        "cash_staked_usd": case.get("entry_cash_usd"),
        "status": case.get("status"),
        "settled_dynamic_pnl_usd": base.settled_dynamic_pnl(case),
        "early_exit_pnl_usd": base.early_exit_pnl(case),
        "open_liquidation_mark_pnl_usd": case.get("dynamic_mark_pnl_usd"),
    } for case in payload["rows"]]
    fields = list(flat[0]) if flat else ["city"]
    csv_path = out / "WEATHERBUCK_MARKET_HYBRID.csv"
    incoming = csv_path.with_name(csv_path.name + ".incoming")
    with incoming.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(flat)
    os.replace(incoming, csv_path)
    summary = payload["summary"]
    cumulative = payload["cumulative"]
    lines = [
        "# WeatherBuck Market-Model Hybrid",
        "",
        "## Накопительный результат",
        "",
        f"- случаев: `{cumulative['cases']}`",
        f"- официально рассчитано: `{cumulative['settled_cases']}`; результат: `${cumulative['dynamic_pnl_usd']}`",
        f"- ранних бумажных выходов: `{cumulative['early_exit_cases']}`; результат: `${cumulative['early_exit_pnl_usd']}`",
        f"- всего закрытых бумажных позиций: `{cumulative['closed_paper_cases']}`; результат после расходов: `${cumulative['closed_paper_pnl_usd']}`",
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
    base.atomic_text(out / "WEATHERBUCK_MARKET_HYBRID.md", "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--full-history", action="store_true")
    parser.add_argument("--control-observation", action="store_true")
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    dates = set(args.dates or [(today + timedelta(days=offset)).isoformat() for offset in (0, 1, 2)])
    journal_days = sorted({today - timedelta(days=1), today, today + timedelta(days=1)})
    max_bytes = None if args.full_history else base.TAIL_BYTES
    rows = (
        row
        for day in journal_days
        for row in (
            base.read_jsonl(
                args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl",
                max_bytes,
            ) or []
        )
    )
    prior = base.read_json(args.outputs / STATE_FILENAME)
    state, opened, screen = build(
        rows,
        dates,
        prior,
        initialize_latest=not bool(prior.get("cases")),
        closed_market_keys=base.confirmed_closed_market_keys(args.outputs, dates),
        allow_new_cases=not args.control_observation,
    )
    base.apply_settlements(state, args.outputs)
    payload = report(state, dates, opened, screen)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
