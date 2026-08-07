#!/usr/bin/env python3
"""Prospective paper strategy for a cheap next degree after confirmed WU heating."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb
from work.build_wu_only_lag_shadow import bucket_bounds, fnum, parse_time, read_json, read_jsonl


OUT = ROOT / "outputs"
STRATEGY_ID = "confirmed_heating_cheap_next_degree"
STRATEGY_NAME_RU = "Дешёвый следующий градус после подтверждённого прогрева"
ENTRY_WINDOW_MINUTES = 25
MAX_PROGRESS_GAP_MINUTES = 240
MAX_OBSERVATION_AGE_SECONDS = 15 * 60
MIN_ENTRY_PRICE = 0.005
MAX_ENTRY_PRICE = 0.20
TP_RETURN = 0.25
STAKE_USD = 1.0


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def load_events(paths: Iterable[Path]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, float]] = set()
    for path in paths:
        for row in read_jsonl(path, 64 * 1024 * 1024) or []:
            maximum = fnum(row.get("effective_local_day_max_native"))
            if maximum is None:
                maximum = fnum(row.get("local_day_max_native"))
            at = parse_time(
                row.get("effective_local_day_max_first_seen_utc")
                or row.get("local_day_max_first_seen_utc")
                or row.get("captured_at_utc")
            )
            station = str(row.get("station") or "")
            market_date = str(row.get("market_date") or "")
            key = (station, market_date, at.isoformat() if at else "", maximum if maximum is not None else -999)
            if not station or not market_date or at is None or maximum is None or key in seen:
                continue
            seen.add(key)
            events.append({
                **row,
                "event_at": at,
                "maximum": maximum,
                "maximum_source": row.get("effective_local_day_max_source") or "wu_fast_current",
                "source_observed_at_utc": row.get("effective_local_day_max_source_observed_at_utc") or row.get("observed_at_utc"),
            })
    return sorted(events, key=lambda row: row["event_at"])


def qualify_events(events: list[dict[str, Any]], started_at: datetime) -> tuple[list[dict[str, Any]], dict[str, int]]:
    accepted: list[dict[str, Any]] = []
    screening: dict[str, int] = defaultdict(int)
    previous: dict[tuple[str, str], dict[str, Any]] = {}
    for event in events:
        key = (str(event.get("station") or ""), str(event.get("market_date") or ""))
        prior = previous.get(key)
        previous[key] = event
        if event["event_at"] < started_at:
            screening["before_prospective_start"] += 1
            continue
        if str(event.get("native_unit") or event.get("market_unit") or "").upper() != "C":
            screening["fahrenheit_deferred"] += 1
            continue
        if event.get("observed_local_date") != event.get("market_date"):
            screening["local_date_not_market_date"] += 1
            continue
        if event.get("market_timing_status") != "open_window":
            screening["market_not_open"] += 1
            continue
        if (fnum(event.get("observation_age_sec")) or 10**9) > MAX_OBSERVATION_AGE_SECONDS:
            screening["wu_observation_stale"] += 1
            continue
        if prior is None:
            screening["no_prior_heating_step"] += 1
            continue
        gap = (event["event_at"] - prior["event_at"]).total_seconds() / 60
        rise = event["maximum"] - prior["maximum"]
        if gap <= 0 or gap > MAX_PROGRESS_GAP_MINUTES:
            screening["prior_heating_step_too_old"] += 1
            continue
        if rise <= 0:
            screening["maximum_not_advancing"] += 1
            continue
        remaining_gain = fnum(event.get("remaining_gain_market"))
        if remaining_gain is not None and remaining_gain <= 0:
            screening["no_remaining_heating_potential"] += 1
            continue
        accepted.append({
            **event,
            "previous_maximum": prior["maximum"],
            "heating_step_c": round(rise, 3),
            "heating_step_minutes": round(gap, 3),
            "target_bucket": event["maximum"] + 1.0,
            "rearm_sequence": int(round(event["maximum"])),
        })
        screening["confirmed_heating_event"] += 1
    return accepted, dict(screening)


def exact_target(row: dict[str, Any], target: float) -> bool:
    lower, upper = bucket_bounds(row.get("bucket_label"))
    return lower is not None and upper is not None and lower == upper and abs(lower - target) < 1e-6


def first_entry(event: dict[str, Any], books: list[dict[str, Any]], stake: float) -> tuple[dict[str, Any] | None, str]:
    deadline = event["event_at"] + timedelta(minutes=ENTRY_WINDOW_MINUTES)
    eligible: list[tuple[datetime, dict[str, Any], dict[str, Any]]] = []
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < event["event_at"] or captured > deadline:
            continue
        if str(row.get("icao") or "") != str(event.get("station") or ""):
            continue
        if str(row.get("local_date") or "") != str(event.get("market_date") or ""):
            continue
        if str(row.get("market_unit") or "").upper() != "C" or str(row.get("side") or "").upper() != "YES":
            continue
        if not exact_target(row, event["target_bucket"]) or row.get("fetch_status") != "ok":
            continue
        fill = arb.buy_fill(row, stake)
        price = fnum(fill.get("avg_price"))
        shares = fnum(fill.get("shares"))
        minimum = fnum(row.get("order_min_size")) or 5.0
        if not fill.get("fully_filled") or price is None or shares is None or shares < minimum:
            continue
        if MIN_ENTRY_PRICE <= price <= MAX_ENTRY_PRICE:
            eligible.append((captured, row, fill))
    if not eligible:
        return None, "no_cheap_executable_next_degree_within_25m"
    _, row, fill = min(eligible, key=lambda item: item[0])
    return {"row": row, "fill": fill}, "cheap_executable_next_degree_found"


def relevant_books(paths: Iterable[Path], events: list[dict[str, Any]], state: dict[str, Any]) -> list[dict[str, Any]]:
    targets = {(str(event["station"]), str(event["market_date"]), float(event["target_bucket"])) for event in events}
    tokens = {str(case.get("token_id") or "") for case in (state.get("cases") or {}).values() if case.get("token_id")}
    if not targets and not tokens:
        return []
    target_map: dict[tuple[str, str], set[float]] = defaultdict(set)
    for station, market_date, target in targets:
        target_map[(station, market_date)].add(target)
    rows: list[dict[str, Any]] = []
    retained: set[tuple[str, str]] = set()
    for path in paths:
        for row in read_jsonl(path, 96 * 1024 * 1024) or []:
            token = str(row.get("token_id") or "")
            key_base = (str(row.get("icao") or ""), str(row.get("local_date") or ""))
            target_match = any(exact_target(row, target) for target in target_map.get(key_base, ()))
            if target_match and token:
                tokens.add(token)
            identity = (token, str(row.get("captured_at_utc") or ""))
            if token in tokens and identity not in retained:
                rows.append(row)
                retained.add(identity)
    return rows


def update_case(case: dict[str, Any], books: list[dict[str, Any]]) -> None:
    if case.get("status") != "open":
        return
    shares = fnum((case.get("entry_fill") or {}).get("shares"))
    opened = parse_time(case.get("opened_at_utc"))
    cost = fnum(case.get("entry_total_cash_usd"))
    if shares is None or opened is None or cost is None:
        return
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < opened:
            continue
        fill = arb.sell_fill(row, shares)
        if not fill.get("fully_filled"):
            continue
        price = fnum(fill.get("avg_price")) or 0.0
        fee = arb.taker_fee(shares, price)
        pnl = float(fill["proceeds_usd"]) - fee - cost
        case["latest_executable_pnl_usd"] = round(pnl, 6)
        case["max_executable_pnl_usd"] = round(max(fnum(case.get("max_executable_pnl_usd")) or pnl, pnl), 6)
        case["last_book_at_utc"] = row.get("captured_at_utc")
        if pnl >= STAKE_USD * TP_RETURN:
            case.update({
                "status": "closed_tp25_depth_proven",
                "closed_at_utc": row.get("captured_at_utc"),
                "exit_fill": fill,
                "exit_fee_usd": round(fee, 8),
                "realized_pnl_usd": round(pnl, 6),
            })
            return


def apply_settlement(case: dict[str, Any], cache: dict[str, Any]) -> None:
    if case.get("status") != "open":
        return
    slug = str(case.get("event_url") or "").split("/event/")[-1].split("?")[0].strip("/")
    record = cache.get(slug)
    prices = record.get("token_settlements") if isinstance(record, dict) else None
    token = str(case.get("token_id") or "")
    if not isinstance(prices, dict) or token not in prices or record.get("resolution_status") != "resolved":
        return
    payout = (fnum((case.get("entry_fill") or {}).get("shares")) or 0) * (fnum(prices[token]) or 0)
    pnl = payout - (fnum(case.get("entry_total_cash_usd")) or STAKE_USD)
    case.update({
        "status": "settled_win" if pnl > 0 else "settled_loss",
        "closed_at_utc": record.get("closed_time") or record.get("checked_at_utc"),
        "realized_pnl_usd": round(pnl, 6),
        "settlement_evidence": "polymarket_resolved_token_outcome",
    })


def build(events: list[dict[str, Any]], books: list[dict[str, Any]], state: dict[str, Any], stake: float, at: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    started_at = parse_time(state.get("prospective_started_at_utc")) or at
    cases = state.get("cases") if isinstance(state.get("cases"), dict) else {}
    candidates = state.get("candidates") if isinstance(state.get("candidates"), dict) else {}
    qualified, screening = qualify_events(events, started_at)
    opened = 0
    for event in qualified:
        key = f"{event['station']}|{event['market_date']}|WU_PROGRESS|{event['maximum']:g}|NEXT|{event['target_bucket']:g}"
        candidate = candidates.setdefault(key, {
            "candidate_key": key,
            "station": event["station"], "city": event.get("city"), "market_date": event["market_date"],
            "wu_event_at_utc": event["event_at"].isoformat(), "previous_max_c": event["previous_maximum"],
            "observed_max_c": event["maximum"], "target_bucket": event["target_bucket"],
            "heating_step_c": event["heating_step_c"], "heating_step_minutes": event["heating_step_minutes"],
            "remaining_gain_at_event": event.get("remaining_gain_market"), "status": "waiting_entry",
            "wu_max_source": event.get("maximum_source"),
            "wu_source_observed_at_utc": event.get("source_observed_at_utc"),
            "city_rearmed_after_maximum": event["maximum"],
        })
        if key in cases:
            continue
        entry, reason = first_entry(event, books, stake)
        candidate["last_screen_reason"] = reason
        if entry is None:
            if at > event["event_at"] + timedelta(minutes=ENTRY_WINDOW_MINUTES):
                candidate["status"] = "expired_no_entry"
            continue
        row, fill = entry["row"], entry["fill"]
        fee = arb.taker_fee(float(fill["shares"]), float(fill["avg_price"]))
        cases[key] = {
            "schema_version": "confirmed_heating_cheap_next_degree_v1", "strategy_id": STRATEGY_ID,
            "strategy_name_ru": STRATEGY_NAME_RU, "candidate_key": key, "station": event["station"],
            "city": event.get("city"), "date": event["market_date"], "event_url": event.get("event_url"),
            "wu_event_at_utc": event["event_at"].isoformat(), "previous_max_c": event["previous_maximum"],
            "observed_max_c": event["maximum"], "target_bucket": event["target_bucket"],
            "heating_step_c": event["heating_step_c"], "heating_step_minutes": event["heating_step_minutes"],
            "remaining_gain_at_event": event.get("remaining_gain_market"), "side": "YES",
            "wu_max_source": event.get("maximum_source"),
            "wu_source_observed_at_utc": event.get("source_observed_at_utc"),
            "city_rearmed_after_maximum": event["maximum"],
            "token_id": str(row.get("token_id") or ""), "opened_at_utc": row.get("captured_at_utc"),
            "entry_fill": fill, "entry_taker_fee_usd": round(fee, 8),
            "entry_total_cash_usd": round(stake + fee, 8), "entry_best_ask": row.get("best_ask"),
            "entry_best_bid": row.get("best_bid"), "entry_book_hash": row.get("book_hash"), "status": "open",
            "paper_only": True, "telegram_sent": False, "order_sent": False,
            "decision_inputs": [
                "WU new daily maximum", "prior WU heating step", "positive remaining heating potential",
                "executable Polymarket book",
            ],
            "models_recorded_not_gating": ["Herbie", "IFS", "AIFS"],
        }
        candidate.update({"status": "opened_paper", "token_id": cases[key]["token_id"], "opened_at_utc": cases[key]["opened_at_utc"]})
        opened += 1
    by_token: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in books:
        by_token[str(row.get("token_id") or "")].append(row)
    settlement = read_json(OUT / "pair_market_settlement_cache.json")
    for case in cases.values():
        update_case(case, by_token.get(str(case.get("token_id") or ""), []))
        apply_settlement(case, settlement)
    closed = [case for case in cases.values() if case.get("status") != "open"]
    pnls = sorted((fnum(case.get("realized_pnl_usd")) or 0 for case in closed), reverse=True)
    summary = {
        "generated_at_utc": at.isoformat(), "prospective_started_at_utc": started_at.isoformat(),
        "strategy_name_ru": STRATEGY_NAME_RU, "all_candidates": len(candidates), "all_cases": len(cases),
        "opened_this_run": opened, "open": sum(case.get("status") == "open" for case in cases.values()),
        "closed": len(closed), "wins": sum((fnum(case.get("realized_pnl_usd")) or 0) > 0 for case in closed),
        "losses": sum((fnum(case.get("realized_pnl_usd")) or 0) <= 0 for case in closed),
        "realized_pnl_usd": round(sum(pnls), 6),
        "realized_pnl_without_best_usd": round(sum(pnls[1:]), 6) if pnls else 0.0,
        "stake_usd_per_case": stake, "screening": screening,
        "policy": (
            "prospective paper only; Celsius exact YES; WU progression; known remaining heating potential must be positive; "
            "executable next-degree ask 0.5c-20c; TP25 on executable bid"
        ),
        "telegram_permission": False, "order_permission": False,
    }
    return {"schema_version": "confirmed_heating_cheap_next_degree_state_v1", "prospective_started_at_utc": started_at.isoformat(), "updated_at_utc": at.isoformat(), "candidates": candidates, "cases": cases}, summary


def write(outputs: Path, state: dict[str, Any], summary: dict[str, Any]) -> None:
    atomic_json(outputs / "confirmed_heating_cheap_next_degree_state.json", state)
    atomic_json(outputs / "confirmed_heating_cheap_next_degree_scorecard.json", {"summary": summary, "rows": list(state["cases"].values()), "candidates": list(state["candidates"].values())})
    lines = [
        "# Дешёвый следующий градус после подтверждённого прогрева", "",
        "Отдельная перспективная бумажная стратегия. Telegram, ордера и live выключены.", "",
        f"- старт наблюдения: `{summary['prospective_started_at_utc']}`",
        f"- кандидаты / входы: `{summary['all_candidates']}/{summary['all_cases']}`",
        f"- открыто / закрыто: `{summary['open']}/{summary['closed']}`",
        f"- победы / поражения: `{summary['wins']}/{summary['losses']}`",
        f"- зафиксированный PnL: `${summary['realized_pnl_usd']}`",
        f"- без крупнейшей победы: `${summary['realized_pnl_without_best_usd']}`", "",
        "Правило: WU делает новый максимум после предыдущего шага прогрева; если оставшийся потенциал нагрева известен, он должен быть положительным; точный YES следующего °C покупается только по исполнимому стакану 0.5-20¢.",
        "Модели записываются для будущего сравнения, но не блокируют вход. Выход: исполнимый +25% либо settlement.", "",
        "## Отсев", "",
    ]
    lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(summary["screening"].items()))
    (outputs / "confirmed_heating_cheap_next_degree_scorecard.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--stake-usd", type=float, default=STAKE_USD)
    parser.add_argument("--now", help="UTC ISO timestamp for deterministic tests")
    args = parser.parse_args()
    at = parse_time(args.now) if args.now else now()
    if at is None:
        raise SystemExit("invalid --now")
    days = {(at - timedelta(days=offset)).date().isoformat() for offset in range(3)}
    event_paths = [args.outputs / f"wu_fast_current_snapshots_{day}.jsonl" for day in sorted(days)]
    events = load_events(event_paths)
    state = read_json(args.outputs / "confirmed_heating_cheap_next_degree_state.json")
    qualified, _ = qualify_events(events, parse_time(state.get("prospective_started_at_utc")) or at)
    market_days = {str(event.get("market_date") or "") for event in qualified}
    market_days.update(
        str(case.get("date") or "")
        for case in (state.get("cases") or {}).values()
        if isinstance(case, dict) and case.get("status") == "open"
    )
    book_paths = [
        args.outputs / "temperature_ladder_books" / f"books_{day}.jsonl"
        for day in sorted(day for day in market_days if day)
    ]
    books = relevant_books(book_paths, qualified, state)
    state, summary = build(events, books, state, args.stake_usd, at)
    write(args.outputs, state, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
