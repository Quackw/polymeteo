#!/usr/bin/env python3
"""EdgeLab: isolated prospective research for weather-market edge hypotheses."""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from build_trajectory_edge_radar import fnum, read_json, read_jsonl, sell
from build_weatherbuck import band, dimensional_blocker, model_snapshot, probability, reconstructed_snapshots
from build_three_bucket_ladder import taker_fee


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
# Prospective research needs recent snapshots, not the historical archive.
# Keeping this bounded prevents a 15-minute observer from competing with the core.
TAIL_BYTES = 16 * 1024 * 1024
STAKE_USD = 1.0
MAX_ENTRY = 0.70
MAX_SPREAD = 0.15
MIN_VALUE_EDGE = 0.08
MIN_REVISION_C = 0.50
MIN_REVISION_EDGE = 0.03
MIN_LADDER_DIVERGENCE = 0.08
SCHEMA = "edge_lab_state_v2"

SAFETY = {
    "shadow_only": True,
    "decision_influence": False,
    "telegram_allowed": False,
    "live_trading_allowed": False,
    "stake_per_opportunity_usd": STAKE_USD,
}

HYPOTHESES_RU = {
    "PROBABILITY_VALUE": "Вероятность корзины выше цены рынка",
    "MODEL_REVISION_SHOCK": "Новый цикл моделей сдвинул прогноз, рынок не догнал",
    "REMAINING_HEAT": "Фактический прогрев оставляет потенциал следующего градуса",
    "LADDER_IMBALANCE": "Распределение всей лестницы не совпадает с моделями",
}

OBSERVATION_REQUIRED_HYPOTHESES = {"REMAINING_HEAT"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(content, encoding="utf-8")
    os.replace(incoming, path)


def market_key(row: dict[str, Any]) -> str:
    return f"{str(row.get('icao') or '').upper()}|{row.get('local_date') or ''}|{row.get('condition_id') or row.get('event_slug') or ''}"


def snapshot_time(rows: list[dict[str, Any]]) -> str:
    return max((str(row.get("captured_at_utc") or "") for row in rows), default="")


def cycle_signature(row: dict[str, Any]) -> str:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    values = []
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        values.append([name, item.get("cycle_utc"), item.get("source_snapshot_utc")])
    return json.dumps(values, sort_keys=True, separators=(",", ":"))


def executable_entry(row: dict[str, Any]) -> tuple[float | None, float | None, list[str]]:
    reasons: list[str] = []
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    price = fnum(fill.get("avg_price"))
    shares = fnum(fill.get("shares_filled") or fill.get("shares"))
    bid = fnum(row.get("best_bid"))
    if row.get("fetch_status") != "ok":
        reasons.append("book_error")
    if not fill.get("fully_filled") or price is None:
        reasons.append("one_dollar_fill_missing")
    elif not 0.005 <= price <= MAX_ENTRY:
        reasons.append("entry_outside_0_5_to_70c")
    if price is not None and bid is not None and price - bid > MAX_SPREAD:
        reasons.append("spread_above_15c")
    if not row.get("token_id"):
        reasons.append("token_missing")
    if shares is None and price:
        shares = STAKE_USD / price
    return price, shares, reasons


def normalized_market_probabilities(rows: list[dict[str, Any]]) -> dict[str, float]:
    values = {str(row.get("token_id")): fnum(row.get("best_ask")) for row in rows}
    total = sum(value for value in values.values() if value is not None and value > 0)
    return {} if total <= 0 else {token: float(value) / total for token, value in values.items() if value is not None}


def evaluate_snapshot(
    rows: list[dict[str, Any]], previous_center: float | None, previous_cycle: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any], Counter]:
    reasons: Counter = Counter()
    yes = [row for row in rows if str(row.get("side") or "").upper() == "YES" and band(row) is not None]
    if not yes:
        return [], {}, Counter({"no_yes_buckets": 1})
    errors = sorted({value for row in yes if (value := dimensional_blocker(row))})
    if errors:
        return [], {}, Counter({f"dimensional_integrity:{value}": 1 for value in errors})
    values, center, spread, details = model_snapshot(yes[0])
    if len(values) < 2 or center is None:
        return [], {}, Counter({"fewer_than_two_fresh_models": 1})
    if spread is not None and spread > 4.0:
        return [], {}, Counter({"model_spread_above_4c": 1})

    market_probs = normalized_market_probabilities(yes)
    current_cycle = cycle_signature(yes[0])
    cycle_changed = previous_cycle is not None and current_cycle != previous_cycle
    revision = None if previous_center is None or not cycle_changed else center - previous_center
    candidates = []
    for row in yes:
        token = str(row.get("token_id") or "")
        p = probability(row, values)
        entry, shares, blocked = executable_entry(row)
        if p is None or entry is None or shares is None:
            blocked.append("probability_or_entry_missing")
        low, high = band(row) or (None, None)
        weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
        observed = fnum(weather.get("observed_max_c")) if weather.get("date_aligned") is True else None
        if observed is not None and high is not None and observed >= high:
            blocked.append("bucket_physically_passed")
        hypotheses = []
        edge = None if p is None or entry is None else p - entry
        if edge is not None and edge >= MIN_VALUE_EDGE:
            hypotheses.append("PROBABILITY_VALUE")
        if revision is not None and abs(revision) >= MIN_REVISION_C and edge is not None and edge >= MIN_REVISION_EDGE:
            bucket_center = ((low + high) / 2.0) if low is not None and high is not None else (low if low is not None else high)
            if bucket_center is not None and ((revision > 0 and bucket_center >= center - 0.5) or (revision < 0 and bucket_center <= center + 0.5)):
                hypotheses.append("MODEL_REVISION_SHOCK")
        remaining = fnum(weather.get("remaining_gain_c"))
        active = str(weather.get("day_state") or "") in {"BUILDING", "UNSTABLE"}
        source_conflicts = weather.get("source_conflict_flags") if isinstance(weather.get("source_conflict_flags"), list) else []
        stale_flags = weather.get("stale_flags") if isinstance(weather.get("stale_flags"), list) else []
        source_usable = weather.get("verification_ready") is not False and not source_conflicts and not stale_flags
        if (
            weather.get("fresh") is True and weather.get("date_aligned") is True and active and source_usable
            and observed is not None and remaining is not None and remaining > 0
            and low is not None and observed < low <= observed + remaining + 0.75
            and edge is not None and edge >= MIN_REVISION_EDGE
        ):
            hypotheses.append("REMAINING_HEAT")
        implied = market_probs.get(token)
        divergence = None if p is None or implied is None else p - implied
        if divergence is not None and divergence >= MIN_LADDER_DIVERGENCE and edge is not None and edge > 0:
            hypotheses.append("LADDER_IMBALANCE")

        for reason in blocked:
            reasons[reason] += 1
        if hypotheses and not blocked:
            candidates.append({
                "row": row, "hypotheses": sorted(set(hypotheses)), "entry": entry, "shares": shares,
                "model_probability": p, "model_edge": edge, "market_normalized_probability": implied,
                "ladder_divergence": divergence, "revision_c": revision,
            })
        elif not hypotheses:
            reasons["no_testable_edge_hypothesis"] += 1
    weather = yes[0].get("weather_facts") if isinstance(yes[0].get("weather_facts"), dict) else {}
    context = {
        "snapshot_at_utc": snapshot_time(yes), "market_unit": yes[0].get("market_unit"),
        "bucket_intervals_are_canonical_celsius": True, "model_values_c": values, "model_center_c": center,
        "model_spread_c": spread, "model_details": details, "model_cycle_signature": current_cycle,
        "model_cycle_changed": cycle_changed, "revision_c": revision,
        "weather_source_evidence": {
            "fresh": weather.get("fresh"), "date_aligned": weather.get("date_aligned"),
            "observation_utc": weather.get("observation_utc"), "source_quality_grade": weather.get("source_quality_grade"),
            "observation_preference": weather.get("observation_preference"),
            "verification_ready": weather.get("verification_ready"),
            "source_conflict_flags": weather.get("source_conflict_flags"), "stale_flags": weather.get("stale_flags"),
        },
    }
    return candidates, context, reasons


def open_trade(candidate: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    row = candidate["row"]
    price, shares = float(candidate["entry"]), float(candidate["shares"])
    key = f"{market_key(row)}|{row.get('token_id')}"
    return {
        "opportunity_id": key, "market_key": market_key(row), "station": str(row.get("icao") or "").upper(),
        "city": row.get("city"), "date": row.get("local_date"), "market_date": row.get("local_date"),
        "bucket": row.get("bucket_label"), "bucket_label": row.get("bucket_label"),
        "side": "YES", "token_id": str(row.get("token_id")), "event_url": row.get("event_url"),
        "opened_at_utc": context.get("snapshot_at_utc") or row.get("captured_at_utc"), "status": "OPEN", "paper_stake_usd": STAKE_USD,
        "entry_avg_ask": price, "entry_shares": shares, "entry_taker_fee_usd": taker_fee(shares, price),
        "entry_best_bid": fnum(row.get("best_bid")), "entry_ask_depth_usd": fnum(row.get("ask_depth_usd")),
        "hypotheses": candidate["hypotheses"], "hypotheses_ru": [HYPOTHESES_RU[value] for value in candidate["hypotheses"]],
        "observation_required": any(value in OBSERVATION_REQUIRED_HYPOTHESES for value in candidate["hypotheses"]),
        "entry_model_probability": candidate["model_probability"], "entry_model_edge": candidate["model_edge"],
        "entry_market_normalized_probability": candidate["market_normalized_probability"],
        "entry_ladder_divergence": candidate["ladder_divergence"], "entry_revision_c": candidate["revision_c"],
        "entry_total_cost_usd": round(STAKE_USD + taker_fee(shares, price), 8),
        "entry_model_context": context, "latest_executable_pnl_usd": None, "best_executable_pnl_usd": None,
        "tp25_hit": False, "tp50_hit": False, "tp100_hit": False, "exit_counterfactuals": [], **SAFETY,
    }


def update_trade(trade: dict[str, Any], row: dict[str, Any]) -> None:
    shares = float(trade.get("entry_shares") or 0.0)
    full, avg_bid, gross_pnl = sell(row.get("bids_top"), shares)
    if not full or avg_bid is None or gross_pnl is None:
        return
    exit_fee = taker_fee(shares, avg_bid)
    pnl = gross_pnl - float(trade.get("entry_taker_fee_usd") or 0.0) - exit_fee
    trade.update({
        "latest_mark_at_utc": row.get("captured_at_utc"), "latest_exit_avg_bid": avg_bid,
        "latest_executable_pnl_usd": round(pnl, 6),
        "best_executable_pnl_usd": round(max(
            pnl if trade.get("best_executable_pnl_usd") is None else float(trade["best_executable_pnl_usd"]), pnl
        ), 6),
    })
    for threshold, field in ((0.25, "tp25_hit"), (0.50, "tp50_hit"), (1.00, "tp100_hit")):
        if pnl >= threshold and not trade.get(field):
            trade[field] = True
            trade["exit_counterfactuals"].append({"rule": field, "at_utc": row.get("captured_at_utc"), "avg_bid": avg_bid, "pnl_usd": round(pnl, 6)})


def build(rows: Iterable[dict[str, Any]], prior: dict[str, Any], initialize_latest: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    state = prior if prior.get("schema_version") == SCHEMA else {
        "schema_version": SCHEMA, "research_started_at_utc": now_iso(), "trades": {}, "markets": {}, **SAFETY,
    }
    snapshots = [snapshot for snapshot in reconstructed_snapshots(rows) if snapshot]
    if initialize_latest:
        latest_by_market: dict[str, list[dict[str, Any]]] = {}
        for snapshot in snapshots:
            latest_by_market[market_key(snapshot[0])] = snapshot
        snapshots = sorted(latest_by_market.values(), key=snapshot_time)
    opened, screen = [], Counter()
    started = parse_time(state.get("research_started_at_utc"))
    for snapshot in snapshots:
        market, captured_text = market_key(snapshot[0]), snapshot_time(snapshot)
        captured = parse_time(captured_text)
        market_state = state["markets"].setdefault(market, {})
        if captured_text <= str(market_state.get("last_processed_at_utc") or ""):
            continue
        if not initialize_latest and not market_state.get("last_processed_at_utc") and started and captured and captured < started:
            continue
        candidates, context, reasons = evaluate_snapshot(
            snapshot, fnum(market_state.get("model_center_c")), market_state.get("model_cycle_signature"),
        )
        screen.update(reasons)
        market_state.update({
            "last_processed_at_utc": captured_text, "model_center_c": context.get("model_center_c"),
            "model_cycle_signature": context.get("model_cycle_signature"), "last_context": context,
        })
        rows_by_token = {str(row.get("token_id")): row for row in snapshot}
        for trade in state["trades"].values():
            if trade.get("market_key") == market and trade.get("token_id") in rows_by_token:
                update_trade(trade, rows_by_token[str(trade["token_id"])])
        for candidate in candidates:
            trade = open_trade(candidate, context)
            existing = state["trades"].get(trade["opportunity_id"])
            if existing:
                existing["hypotheses"] = sorted(set(existing.get("hypotheses", [])) | set(trade["hypotheses"]))
                existing["hypotheses_ru"] = [HYPOTHESES_RU[value] for value in existing["hypotheses"]]
                continue
            state["trades"][trade["opportunity_id"]] = trade
            opened.append(trade)
    state["updated_at_utc"] = now_iso()
    cumulative = Counter(state.get("cumulative_screen_reasons", {})); cumulative.update(screen)
    state["cumulative_screen_reasons"] = dict(cumulative)
    return state, opened, screen


def make_report(state: dict[str, Any], opened: list[dict[str, Any]], screen: Counter) -> dict[str, Any]:
    rows = sorted(state["trades"].values(), key=lambda row: str(row.get("opened_at_utc")))
    for row in rows:
        row.setdefault("market_date", row.get("date"))
        row.setdefault("bucket_label", row.get("bucket"))
        row["observation_required"] = any(
            value in OBSERVATION_REQUIRED_HYPOTHESES for value in row.get("hypotheses", [])
        )
    by_hypothesis = {}
    for hypothesis in HYPOTHESES_RU:
        cohort = [row for row in rows if hypothesis in row.get("hypotheses", [])]
        by_hypothesis[hypothesis] = {
            "name_ru": HYPOTHESES_RU[hypothesis], "opportunities": len(cohort),
            "tp25": sum(bool(row.get("tp25_hit")) for row in cohort),
            "tp50": sum(bool(row.get("tp50_hit")) for row in cohort),
            "tp100": sum(bool(row.get("tp100_hit")) for row in cohort),
            "latest_executable_mark_usd": round(sum(float(row.get("latest_executable_pnl_usd") or 0) for row in cohort), 6),
        }
    summary = {
        "schema_version": "edge_lab_report_v2", "generated_at_utc": state["updated_at_utc"],
        "unique_opportunities": len(rows), "opportunities": len(rows), "opened_this_run": len(opened),
        "hypothesis_memberships": sum(len(row.get("hypotheses", [])) for row in rows),
        "paper_principal_staked_usd": round(sum(float(row.get("paper_stake_usd") or 0) for row in rows), 2),
        "paper_total_entry_cost_usd": round(sum(float(row.get("entry_total_cost_usd") or 0) for row in rows), 6),
        "tp25": sum(bool(row.get("tp25_hit")) for row in rows), "tp50": sum(bool(row.get("tp50_hit")) for row in rows),
        "tp100": sum(bool(row.get("tp100_hit")) for row in rows),
        "latest_executable_mark_usd": round(sum(float(row.get("latest_executable_pnl_usd") or 0) for row in rows), 6),
        "best_executable_pnl_usd": round(sum(float(row.get("best_executable_pnl_usd") or 0) for row in rows), 6),
        "by_hypothesis": by_hypothesis, "screen_reasons_this_run": dict(screen.most_common()),
        "cumulative_screen_reasons": state.get("cumulative_screen_reasons", {}), **SAFETY,
    }
    return {"summary": summary, "rows": rows}


def write_outputs(outputs: Path, state: dict[str, Any], report: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(outputs / "edge_lab_state.json", state)
    atomic_json(outputs / "EDGE_LAB.json", report)
    if opened:
        with (outputs / "edge_lab_events_v2.jsonl").open("a", encoding="utf-8") as handle:
            for row in opened:
                handle.write(json.dumps({"event": "PAPER_OPEN", **row}, ensure_ascii=False, sort_keys=True) + "\n")
    summary = report["summary"]
    lines = [
        "# EdgeLab", "", "Четвёртый независимый исследовательский слой. Не влияет на сделки и Telegram.", "",
        f"- Бумажных возможностей: `{summary['opportunities']}`",
        f"- Вложено виртуально: `${summary['paper_principal_staked_usd']}`",
        f"- Полная стоимость входов с комиссиями: `${summary['paper_total_entry_cost_usd']}`",
        f"- Достигли +25% / +50% / +100%: `{summary['tp25']} / {summary['tp50']} / {summary['tp100']}`",
        f"- Текущая исполнимая оценка: `${summary['latest_executable_mark_usd']}`", "",
        "| Гипотеза | Случаи | +25% | +50% | +100% | Текущая оценка |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for value in summary["by_hypothesis"].values():
        lines.append(f"| {value['name_ru']} | {value['opportunities']} | {value['tp25']} | {value['tp50']} | {value['tp100']} | ${value['latest_executable_mark_usd']} |")
    atomic_text(outputs / "EDGE_LAB.md", "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    today = datetime.now(timezone.utc).date()
    days = [today - timedelta(days=1), today, today + timedelta(days=1), today + timedelta(days=2)]
    rows = (row for day in days for row in (read_jsonl(args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl", TAIL_BYTES) or []))
    prior = read_json(args.outputs / "edge_lab_state.json")
    state, opened, screen = build(rows, prior, initialize_latest=not bool(prior.get("trades")))
    report = make_report(state, opened, screen)
    write_outputs(args.outputs, state, report, opened)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
