#!/usr/bin/env python3
"""Paper-only $1 x 3 adjacent temperature-bucket portfolio simulator."""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import os
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from build_trajectory_edge_radar import fnum, local_entry_context, read_json, read_jsonl, sell
from settlement_guard import settlement_time_gate


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TAIL_BYTES = 96 * 1024 * 1024
LEG_STAKE_USD = 1.0
LEGS = 3
TOTAL_STAKE_USD = LEG_STAKE_USD * LEGS
MAX_LEG_ASK = 0.30
MAX_SPREAD = 0.08
WEATHER_TAKER_RATE = 0.05


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def taker_fee(shares: float, price: float) -> float:
    return shares * WEATHER_TAKER_RATE * price * (1.0 - price)


def interval(row: dict[str, Any]) -> tuple[float, float] | None:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    value = features.get("bucket_interval_c") if isinstance(features.get("bucket_interval_c"), dict) else {}
    low, high = fnum(value.get("low")), fnum(value.get("high"))
    if low is None or high is None or low >= high:
        return None
    return low, high


def model_values(row: dict[str, Any]) -> list[float]:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    values = []
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        value = fnum(item.get("adjusted_tmax_c") if name == "herbie" else item.get("tmax_c"))
        if value is not None:
            values.append(value)
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    guidance = weather.get("us_model_guidance_shadow") if isinstance(weather.get("us_model_guidance_shadow"), dict) else {}
    for name in ("hrrr", "nbm"):
        item = guidance.get(name) if isinstance(guidance.get(name), dict) else {}
        value = fnum(item.get("tmax_c"))
        if value is not None:
            values.append(value)
    return values


def entry_leg(row: dict[str, Any], role: str) -> dict[str, Any] | None:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    price = fnum(fill.get("avg_price"))
    bid = fnum(row.get("best_bid"))
    token = str(row.get("token_id") or "")
    band = interval(row)
    if (
        not token or band is None or row.get("fetch_status") != "ok" or not fill.get("fully_filled")
        or price is None or not 0.005 <= price <= MAX_LEG_ASK or bid is None or price - bid > MAX_SPREAD
    ):
        return None
    shares = fnum(fill.get("shares_filled") or fill.get("shares")) or LEG_STAKE_USD / price
    probability_row = (row.get("model_features") or {}).get("exact_bucket_probability") or {}
    return {
        "role": role, "bucket": row.get("bucket_label"), "token_id": token,
        "interval_low_c": band[0], "interval_high_c": band[1],
        "entry_avg_ask": price, "entry_bid": bid, "shares": shares,
        "entry_taker_fee_usd": taker_fee(shares, price),
        "model_probability": fnum(probability_row.get("probability")),
        "event_url": row.get("event_url"),
        "latest_exit_avg_bid": None, "latest_net_proceeds_usd": None,
        "peak_net_proceeds_usd": None, "leg_tp25_hit": False,
    }


def choose_ladder(snapshot: list[dict[str, Any]], date: str) -> tuple[dict[str, Any] | None, list[str]]:
    blockers = []
    yes_rows = [row for row in snapshot if str(row.get("side")) == "YES" and interval(row) is not None]
    yes_rows.sort(key=lambda row: sum(interval(row) or (0.0, 0.0)) / 2.0)
    if len(yes_rows) < LEGS:
        return None, ["fewer_than_three_finite_yes_buckets"]
    reference = yes_rows[0]
    weather = reference.get("weather_facts") if isinstance(reference.get("weather_facts"), dict) else {}
    local_context, time_blocker = local_entry_context(reference)
    values = model_values(reference)
    if str(reference.get("local_date") or "") != date:
        blockers.append("other_market_date")
    if weather.get("fresh") is not True or weather.get("date_aligned") is not True:
        blockers.append("weather_not_fresh_and_aligned")
    if str(weather.get("day_state") or "") not in {"BUILDING", "UNSTABLE"}:
        blockers.append("warming_not_active")
    if str(weather.get("time_of_day_phase") or "") not in {"morning", "midday"}:
        blockers.append("outside_active_phase")
    if time_blocker:
        blockers.append(time_blocker)
    if len(values) < 2:
        blockers.append("fewer_than_two_models")
    model_center = statistics.median(values) if values else None
    if values and max(values) - min(values) > 2.5:
        blockers.append("model_spread_above_2_5c")
    if blockers or model_center is None:
        return None, blockers
    center_index = min(
        range(len(yes_rows)),
        key=lambda index: abs(sum(interval(yes_rows[index]) or (0.0, 0.0)) / 2.0 - model_center),
    )
    if center_index == 0 or center_index == len(yes_rows) - 1:
        return None, ["model_center_has_no_two_sided_neighbors"]
    selected = yes_rows[center_index - 1:center_index + 2]
    selected_intervals = [interval(row) for row in selected]
    if any(value is None for value in selected_intervals):
        return None, ["ladder_interval_missing"]
    finite_intervals = [value for value in selected_intervals if value is not None]
    if abs(finite_intervals[0][1] - finite_intervals[1][0]) > 0.11 or abs(finite_intervals[1][1] - finite_intervals[2][0]) > 0.11:
        return None, ["three_buckets_not_contiguous"]
    observed_max = fnum(weather.get("observed_max_c"))
    target_gap = None if observed_max is None else max(finite_intervals[1][0] - observed_max, 0.0)
    if target_gap is None or target_gap > 4.0:
        return None, ["model_center_more_than_4c_from_observed_max"]
    roles = ("PREVIOUS", "MODEL_CENTER", "NEXT")
    legs = [entry_leg(row, role) for row, role in zip(selected, roles)]
    if any(leg is None for leg in legs):
        return None, ["one_or_more_legs_not_executable_below_30c"]
    valid_legs = [leg for leg in legs if leg is not None]
    if len({leg["token_id"] for leg in valid_legs}) != LEGS:
        return None, ["duplicate_token_in_ladder"]
    entry_fees = sum(float(leg["entry_taker_fee_usd"]) for leg in valid_legs)
    band_probability_values = [fnum(leg.get("model_probability")) for leg in valid_legs]
    band_probability = None if any(value is None for value in band_probability_values) else min(1.0, sum(float(value) for value in band_probability_values if value is not None))
    return {
        "schema_version": "three_bucket_ladder_case_v2",
        "case_key": f"{reference.get('icao')}|{date}",
        "opened_at_utc": reference.get("captured_at_utc"), "station": reference.get("icao"),
        "city": reference.get("city"), "date": date, "model_center_c": model_center,
        "model_values_c": values, "model_spread_c": max(values) - min(values),
        "observed_max_c": observed_max, "target_gap_c": target_gap,
        "remaining_gain_c": fnum(weather.get("remaining_gain_c")),
        "day_state": weather.get("day_state"), "time_of_day_phase": weather.get("time_of_day_phase"),
        **local_context, "legs": valid_legs, "entry_cash_usd": TOTAL_STAKE_USD,
        "entry_taker_fees_usd": entry_fees, "entry_total_cost_usd": TOTAL_STAKE_USD + entry_fees,
        "band_model_probability": band_probability,
        "settlement_pnl_by_bucket": {
            str(leg["bucket"]): float(leg["shares"]) - TOTAL_STAKE_USD - entry_fees for leg in valid_legs
        },
        "status": "OPEN", "portfolio_tp25_hit": False, "single_leg_cover_tp25_hit": False,
        "depth_observations": 0, "telegram_sent": False, "live_order_allowed": False,
    }, []


def update_case(case: dict[str, Any], snapshot: list[dict[str, Any]]) -> None:
    by_token = {str(row.get("token_id")): row for row in snapshot if row.get("token_id")}
    if not all(str(leg["token_id"]) in by_token for leg in case["legs"]):
        return
    at = str(snapshot[0].get("captured_at_utc") or "")
    if at < str(case.get("opened_at_utc") or ""):
        return
    # Build the complete portfolio mark first. A partial snapshot must not
    # overwrite one leg while the case-level mark remains at an older time.
    observations = []
    for leg in case["legs"]:
        row = by_token[str(leg["token_id"])]
        full, average, gross_pnl = sell(row.get("bids_top"), float(leg["shares"]))
        if not full or average is None or gross_pnl is None:
            return
        gross_proceeds = float(leg["shares"]) * average
        exit_fee = taker_fee(float(leg["shares"]), average)
        net_proceeds = gross_proceeds - exit_fee
        observations.append((leg, average, net_proceeds))

    total_net_proceeds = sum(item[2] for item in observations)
    best_single = max(item[2] for item in observations)
    for leg, average, net_proceeds in observations:
        leg["latest_exit_avg_bid"] = round(average, 6)
        leg["latest_net_proceeds_usd"] = round(net_proceeds, 6)
        leg["latest_exit_at_utc"] = at
        if net_proceeds > (fnum(leg.get("peak_net_proceeds_usd")) or 0.0):
            leg["peak_net_proceeds_usd"] = round(net_proceeds, 6)
            leg["peak_at_utc"] = at
        if not leg.get("leg_tp25_hit") and net_proceeds - LEG_STAKE_USD - float(leg["entry_taker_fee_usd"]) >= 0.25:
            leg["leg_tp25_hit"] = True
            leg["leg_tp25_at_utc"] = at
    case["depth_observations"] = int(case.get("depth_observations") or 0) + 1
    portfolio_pnl = total_net_proceeds - TOTAL_STAKE_USD - float(case["entry_taker_fees_usd"])
    case["latest_at_utc"] = at
    case["latest_portfolio_exit_pnl_usd"] = round(portfolio_pnl, 6)
    if portfolio_pnl > (fnum(case.get("peak_portfolio_exit_pnl_usd")) or -TOTAL_STAKE_USD):
        case["peak_portfolio_exit_pnl_usd"] = round(portfolio_pnl, 6)
        case["peak_portfolio_exit_at_utc"] = at
    if not case.get("portfolio_tp25_hit") and portfolio_pnl >= TOTAL_STAKE_USD * 0.25:
        case["portfolio_tp25_hit"] = True
        case["portfolio_tp25_at_utc"] = at
        case["portfolio_tp25_pnl_usd"] = round(portfolio_pnl, 6)
        case["status"] = "PORTFOLIO_TP25_DEPTH_PROVEN"
    single_cover_pnl = best_single - TOTAL_STAKE_USD - float(case["entry_taker_fees_usd"])
    if not case.get("single_leg_cover_tp25_hit") and single_cover_pnl >= TOTAL_STAKE_USD * 0.25:
        case["single_leg_cover_tp25_hit"] = True
        case["single_leg_cover_tp25_at_utc"] = at
        case["single_leg_cover_tp25_pnl_usd"] = round(single_cover_pnl, 6)


def snapshots(rows: Iterable[dict[str, Any]]) -> Iterable[list[dict[str, Any]]]:
    key = lambda row: (str(row.get("captured_at_utc")), str(row.get("icao")), str(row.get("local_date")))
    for _, group in itertools.groupby(rows, key=key):
        yield list(group)


def build(rows: Iterable[dict[str, Any]], date: str, prior: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    cases = prior.get("cases", {}) if prior.get("schema_version") == "three_bucket_ladder_state_v2" else {}
    opened, screen = [], Counter()
    for snapshot in snapshots(rows):
        if not snapshot or str(snapshot[0].get("local_date")) != date:
            continue
        station = str(snapshot[0].get("icao") or "")
        key = f"{station}|{date}"
        if key not in cases:
            case, blockers = choose_ladder(snapshot, date)
            if case is None:
                screen.update(blockers)
                continue
            cases[key] = case
            opened.append(json.loads(json.dumps(case)))
        update_case(cases[key], snapshot)
    state = {
        "schema_version": "three_bucket_ladder_state_v2",
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cases": cases,
    }
    return state, opened, screen


def reset_market_marks(state: dict[str, Any]) -> None:
    """Clear quote-derived fields while preserving the original paper entries."""
    case_fields = (
        "latest_at_utc", "latest_portfolio_exit_pnl_usd",
        "peak_portfolio_exit_pnl_usd", "peak_portfolio_exit_at_utc",
        "portfolio_tp25_at_utc", "portfolio_tp25_pnl_usd",
        "single_leg_cover_tp25_at_utc", "single_leg_cover_tp25_pnl_usd",
    )
    leg_fields = (
        "latest_exit_avg_bid", "latest_net_proceeds_usd", "latest_exit_at_utc",
        "peak_net_proceeds_usd", "peak_at_utc", "leg_tp25_at_utc",
    )
    for case in state.get("cases", {}).values():
        for field in case_fields:
            case.pop(field, None)
        case["depth_observations"] = 0
        case["portfolio_tp25_hit"] = False
        case["single_leg_cover_tp25_hit"] = False
        if case.get("settlement_status") != "SETTLED":
            case["status"] = "OPEN"
        for leg in case.get("legs", []):
            for field in leg_fields:
                leg.pop(field, None)
            leg["leg_tp25_hit"] = False


def policy_pnl(case: dict[str, Any]) -> float:
    if case.get("settlement_status") == "SETTLED":
        return fnum(case.get("settlement_pnl_usd")) or 0.0
    if case.get("portfolio_tp25_hit"):
        return fnum(case.get("portfolio_tp25_pnl_usd")) or 0.0
    latest = fnum(case.get("latest_portfolio_exit_pnl_usd"))
    return latest if latest is not None else -float(case.get("entry_total_cost_usd") or TOTAL_STAKE_USD)


def clear_unconfirmed_settlement(case: dict[str, Any]) -> None:
    for field in (
        "settlement_status", "settlement_truth_c", "settlement_source",
        "settlement_winning_bucket", "settlement_payout_usd", "settlement_pnl_usd",
    ):
        case.pop(field, None)
    case["status"] = "PORTFOLIO_TP25_DEPTH_PROVEN" if case.get("portfolio_tp25_hit") else "OPEN"


def apply_settlements(
    state: dict[str, Any],
    out: Path,
    *,
    now: datetime | None = None,
) -> None:
    by_date: dict[str, dict[str, dict[str, Any]]] = {}
    for case in state.get("cases", {}).values():
        date = str(case.get("date") or "")
        if date not in by_date:
            payload = read_json(out / f"weather_city_passports_{date}.json")
            by_date[date] = {str(row.get("station")): row for row in payload.get("rows", []) if isinstance(row, dict)}
        station = str(case.get("station") or "")
        passport = by_date[date].get(station, {})
        gate = settlement_time_gate(station, date, now=now)
        case["settlement_gate"] = gate
        if not gate["allowed"]:
            clear_unconfirmed_settlement(case)
            continue
        truth = fnum(passport.get("source_lag_official_max_c") or passport.get("observed_max_c"))
        confirmed = str(passport.get("official_source_status") or "") == "confirmed"
        closed = str(passport.get("audit_status") or "") == "closed"
        if truth is None or not confirmed or not closed:
            clear_unconfirmed_settlement(case)
            continue
        winner = next(
            (leg for leg in case.get("legs", []) if float(leg["interval_low_c"]) <= truth < float(leg["interval_high_c"])),
            None,
        )
        case["settlement_status"] = "SETTLED"
        case["settlement_truth_c"] = truth
        case["settlement_source"] = passport.get("official_provider")
        case["settlement_winning_bucket"] = None if winner is None else winner.get("bucket")
        payout = 0.0 if winner is None else float(winner["shares"])
        case["settlement_payout_usd"] = round(payout, 6)
        case["settlement_pnl_usd"] = round(payout - float(case["entry_total_cost_usd"]), 6)
        case["status"] = "SETTLED_BAND_WIN" if winner is not None else "SETTLED_OUTSIDE_BAND"


def report(state: dict[str, Any], date: str, opened: list[dict[str, Any]], screen: Counter) -> dict[str, Any]:
    rows = sorted((case for case in state["cases"].values() if case.get("date") == date), key=lambda case: str(case.get("opened_at_utc")))
    all_cases = list(state["cases"].values())
    settled = [case for case in all_cases if case.get("settlement_status") == "SETTLED"]
    summary = {
        "schema_version": "three_bucket_ladder_summary_v2", "generated_at_utc": state["updated_at_utc"],
        "date": date, "cases": len(rows), "opened_this_run": len(opened),
        "portfolio_tp25_depth_proven": sum(bool(case.get("portfolio_tp25_hit")) for case in rows),
        "single_leg_cover_tp25": sum(bool(case.get("single_leg_cover_tp25_hit")) for case in rows),
        "policy_pnl_usd": round(sum(policy_pnl(case) for case in rows), 6),
        "cash_staked_usd": round(sum(float(case.get("entry_cash_usd") or 0) for case in rows), 2),
        "all_dates_cases": len(all_cases), "all_dates_settled": len(settled),
        "all_dates_settlement_pnl_usd": round(sum(float(case.get("settlement_pnl_usd") or 0) for case in settled), 6),
        "screen_reasons": dict(screen.most_common()),
        "policy": "$1 each in previous/model/next bucket; each ask <=30c; active warming; >=2 models; executable depth; weather taker fees on entry and exit",
        "safety": "shadow paper only; no Telegram, live, risk, or order changes",
    }
    return {"summary": summary, "rows": rows}


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / "three_bucket_ladder_state.json", state)
    atomic_json(out / "THREE_BUCKET_LADDER.json", payload)
    if opened:
        with (out / "three_bucket_ladder_journal.jsonl").open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    flat = []
    for case in payload["rows"]:
        flat.append({
            "city": case.get("city"), "station": case.get("station"), "date": case.get("date"),
            "opened_at_utc": case.get("opened_at_utc"), "entry_local_time": case.get("entry_local_time"),
            "buckets": "/".join(str(leg.get("bucket")) for leg in case.get("legs", [])),
            "asks": "/".join(str(leg.get("entry_avg_ask")) for leg in case.get("legs", [])),
            "portfolio_tp25_hit": case.get("portfolio_tp25_hit"),
            "single_leg_cover_tp25_hit": case.get("single_leg_cover_tp25_hit"),
            "policy_pnl_usd": policy_pnl(case), "status": case.get("status"),
        })
    fields = list(flat[0]) if flat else ["city"]
    with (out / "THREE_BUCKET_LADDER.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(flat)
    summary = payload["summary"]
    lines = [
        "# Three-Bucket Ladder", "", f"- cases: `{summary['cases']}`", f"- cash staked: `${summary['cash_staked_usd']}`",
        f"- portfolio TP25: `{summary['portfolio_tp25_depth_proven']}`", f"- single-leg cover TP25: `{summary['single_leg_cover_tp25']}`",
        f"- policy PnL: `${summary['policy_pnl_usd']}`", f"- safety: `{summary['safety']}`", "",
        "| City | Local entry | Buckets | Asks | Portfolio TP25 | Single leg covers | PnL/mark |",
        "|---|---|---|---|---|---|---:|",
    ]
    for row in flat:
        lines.append(f"| {row['city']} | {row['entry_local_time']} | {row['buckets']} | {row['asks']} | {row['portfolio_tp25_hit']} | {row['single_leg_cover_tp25_hit']} | {row['policy_pnl_usd']} |")
    (out / "THREE_BUCKET_LADDER.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--full-history", action="store_true")
    parser.add_argument("--rebuild-marks", action="store_true")
    args = parser.parse_args()
    day = datetime.fromisoformat(args.date).date()
    paths = [
        args.outputs / "temperature_ladder_books" / f"books_{(day - timedelta(days=1)).isoformat()}.jsonl",
        args.outputs / "temperature_ladder_books" / f"books_{args.date}.jsonl",
    ]
    max_bytes = None if args.full_history else TAIL_BYTES
    rows = (row for path in paths for row in (read_jsonl(path, max_bytes) or []))
    prior = read_json(args.outputs / "three_bucket_ladder_state.json")
    if args.rebuild_marks:
        reset_market_marks(prior)
    state, opened, screen = build(rows, args.date, prior)
    apply_settlements(state, args.outputs)
    payload = report(state, args.date, opened, screen)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
