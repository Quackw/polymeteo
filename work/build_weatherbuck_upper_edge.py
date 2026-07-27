#!/usr/bin/env python3
"""Paper-only WeatherBuck cohort for the hotter edge of a market corridor.

The existing WeatherBuck cohorts remain unchanged controls.  This cohort reads
the already captured Market-First cases and follows exactly one $1 leg:
the third-ranked leg, but only when it is hotter than the market's first-ranked
leg.  The primary policy is hold to official settlement.  Historical reference
statistics are reported separately and never mixed into the prospective result.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


OUT = Path("/opt/weather-hunt/new-chat/outputs")
SOURCE_FILENAME = "weatherbuck_market_first_state.json"
STATE_FILENAME = "weatherbuck_upper_edge_state.json"
REPORT_FILENAME = "WEATHERBUCK_UPPER_EDGE.json"
JOURNAL_FILENAME = "weatherbuck_upper_edge_journal.jsonl"
SCHEMA_VERSION = "weatherbuck_upper_edge_state_v1"
PAPER_STAKE_USD = 1.0


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def atomic_text(path: Path, payload: str) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(payload, encoding="utf-8")
    os.replace(incoming, path)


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


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def leg_center(leg: dict[str, Any]) -> float | None:
    low = fnum(leg.get("interval_low_c"))
    high = fnum(leg.get("interval_high_c"))
    if low is not None and high is not None:
        return (low + high) / 2.0
    if low is not None:
        return low
    if high is not None:
        return high
    return None


def ranked_leg(case: dict[str, Any], rank: int) -> dict[str, Any] | None:
    for leg in case.get("legs", []):
        if int(fnum(leg.get("rank")) or 0) == rank:
            return leg
    return None


def classify_case(case: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    first = ranked_leg(case, 1)
    third = ranked_leg(case, 3)
    if first is None:
        return None, "missing_rank_1"
    if third is None:
        return None, "missing_rank_3"
    first_center = leg_center(first)
    third_center = leg_center(third)
    if first_center is None or third_center is None:
        return None, "open_ended_or_unknown_temperature_band"
    if third_center <= first_center:
        return None, "rank_3_not_hotter_than_rank_1"
    return third, "selected_hotter_rank_3"


def entry_total_cost(leg: dict[str, Any]) -> float:
    return PAPER_STAKE_USD + float(fnum(leg.get("entry_taker_fee_usd")) or 0.0)


def hold_result(source_case: dict[str, Any], leg: dict[str, Any]) -> float | None:
    if source_case.get("settlement_status") != "SETTLED":
        return None
    settlements = source_case.get("settlement_token_prices")
    if not isinstance(settlements, dict):
        return None
    settlement = fnum(settlements.get(str(leg.get("token_id"))))
    shares = fnum(leg.get("shares"))
    if settlement is None or shares is None:
        return None
    return shares * settlement - entry_total_cost(leg)


def price_band(price: float | None) -> str:
    if price is None:
        return "unknown"
    if price < 0.10:
        return "below_10c"
    if price < 0.20:
        return "10_to_20c"
    if price < 0.30:
        return "20_to_30c"
    return "30c_or_higher"


def prospective_case(source_key: str, source_case: dict[str, Any], leg: dict[str, Any]) -> dict[str, Any]:
    selected = copy.deepcopy(leg)
    selected["source_rank"] = 3
    selected["relation_to_market_leader"] = "hotter"
    selected["entry_price_band"] = price_band(fnum(selected.get("entry_avg_ask")))
    return {
        "schema_version": "weatherbuck_upper_edge_case_v1",
        "case_key": source_key,
        "source_case_key": source_key,
        "source_schema_version": source_case.get("schema_version"),
        "city": source_case.get("city"),
        "station": source_case.get("station"),
        "date": source_case.get("date"),
        "opened_at_utc": source_case.get("opened_at_utc"),
        "event_url": source_case.get("event_url"),
        "market_corridor": source_case.get("market_corridor"),
        "market_corridor_meta": source_case.get("market_corridor_meta"),
        "model_center_c": source_case.get("model_center_c"),
        "model_spread_c": source_case.get("model_spread_c"),
        "paper_stake_usd": PAPER_STAKE_USD,
        "entry_total_cost_usd": entry_total_cost(selected),
        "selected_leg": selected,
        "primary_exit_policy": "HOLD_TO_OFFICIAL_SETTLEMENT",
        "status": "OPEN",
        "paper_only": True,
        "live_order_allowed": False,
        "telegram_sent": False,
    }


def update_case(target: dict[str, Any], source_case: dict[str, Any]) -> None:
    source_leg = ranked_leg(source_case, 3)
    if source_leg is None:
        target["source_sync_status"] = "rank_3_missing_after_open"
        return
    target["source_sync_status"] = "synced"
    target["source_leg_status"] = source_leg.get("status")
    target["source_dynamic_exit_reason"] = source_leg.get("exit_reason")
    target["latest_source_at_utc"] = source_case.get("latest_at_utc")
    target["settlement_status"] = source_case.get("settlement_status")
    target["settled_at_utc"] = source_case.get("settled_at_utc")
    target["settlement_evidence"] = source_case.get("settlement_evidence")
    target["settlement_truth_c"] = source_case.get("settlement_truth_c")

    result = hold_result(source_case, target["selected_leg"])
    if result is not None:
        target["status"] = "SETTLED"
        target["hold_settlement_pnl_usd"] = round(result, 8)
        target["latest_mark_pnl_usd"] = round(result, 8)
        target["latest_mark_reason"] = "official_settlement"
        return

    latest_net = fnum(source_leg.get("latest_net_proceeds_usd"))
    if source_leg.get("status") == "OPEN" and latest_net is not None:
        target["latest_mark_pnl_usd"] = round(latest_net - float(target["entry_total_cost_usd"]), 8)
        target["latest_mark_reason"] = "current_executable_bid_from_source_leg"
    else:
        target["latest_mark_pnl_usd"] = None
        target["latest_mark_reason"] = "source_dynamic_exit_ignored_by_hold_policy"


def historical_reference(source_cases: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[float]] = defaultdict(list)
    by_date: dict[str, list[float]] = defaultdict(list)
    observations = Counter()
    for case in source_cases.values():
        leg, reason = classify_case(case)
        observations[reason] += 1
        if leg is None:
            continue
        result = hold_result(case, leg)
        if result is None:
            continue
        groups["hotter_rank_3_all"].append(result)
        groups[price_band(fnum(leg.get("entry_avg_ask")))].append(result)
        by_date[str(case.get("date") or "unknown")].append(result)

    def stats(values: list[float]) -> dict[str, Any]:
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

    return {
        "evidence_class": "historical_reference_only_not_prospective",
        "groups": {name: stats(values) for name, values in sorted(groups.items())},
        "by_date": {date: stats(values) for date, values in sorted(by_date.items())},
        "source_observations": dict(observations),
    }


def build(
    source: dict[str, Any],
    prior: dict[str, Any],
    *,
    now: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    source_cases = source.get("cases") if isinstance(source.get("cases"), dict) else {}
    if prior.get("schema_version") == SCHEMA_VERSION:
        cases = prior.get("cases") if isinstance(prior.get("cases"), dict) else {}
        started_at = str(prior.get("research_started_at_utc"))
    else:
        cases = {}
        started_at = now.replace(microsecond=0).isoformat()
    cutoff = parse_time(started_at) or now
    opened: list[dict[str, Any]] = []
    observations = Counter()

    for source_key, source_case in source_cases.items():
        opened_at = parse_time(source_case.get("opened_at_utc"))
        if source_key not in cases:
            if opened_at is None or opened_at < cutoff:
                observations["before_prospective_start"] += 1
                continue
            leg, reason = classify_case(source_case)
            observations[reason] += 1
            if leg is None:
                continue
            cases[source_key] = prospective_case(source_key, source_case, leg)
            opened.append(copy.deepcopy(cases[source_key]))
        update_case(cases[source_key], source_case)

    state = {
        "schema_version": SCHEMA_VERSION,
        "research_started_at_utc": started_at,
        "updated_at_utc": now.replace(microsecond=0).isoformat(),
        "source_filename": SOURCE_FILENAME,
        "cases": cases,
    }
    return state, opened, observations


def report(
    state: dict[str, Any],
    source: dict[str, Any],
    opened: list[dict[str, Any]],
    observations: Counter,
) -> dict[str, Any]:
    cases = list(state.get("cases", {}).values())
    closed = [case for case in cases if case.get("status") == "SETTLED"]
    open_cases = [case for case in cases if case.get("status") != "SETTLED"]
    closed_pnl = [float(case.get("hold_settlement_pnl_usd") or 0.0) for case in closed]
    open_marks = [
        float(case["latest_mark_pnl_usd"])
        for case in open_cases
        if fnum(case.get("latest_mark_pnl_usd")) is not None
    ]
    return {
        "schema_version": "weatherbuck_upper_edge_report_v1",
        "generated_at_utc": state["updated_at_utc"],
        "paper_only": True,
        "live_permission": False,
        "telegram_permission": False,
        "order_permission": False,
        "policy_ru": (
            "Одна бумажная позиция $1 на город: третья по рыночному рангу корзина, "
            "только если она горячее лидера; основной выход — официальный исход."
        ),
        "summary": {
            "prospective_cases": len(cases),
            "opened_this_run": len(opened),
            "officially_closed": len(closed),
            "open": len(open_cases),
            "wins": sum(value > 0 for value in closed_pnl),
            "losses": sum(value < 0 for value in closed_pnl),
            "pnl_after_costs_usd": round(sum(closed_pnl), 6),
            "pnl_without_largest_winner_usd": (
                round(sum(closed_pnl) - max(closed_pnl), 6) if closed_pnl else 0.0
            ),
            "open_executable_mark_pnl_usd": round(sum(open_marks), 6),
            "open_with_current_mark": len(open_marks),
            "observations_this_run": dict(observations),
        },
        "historical_reference": historical_reference(
            source.get("cases") if isinstance(source.get("cases"), dict) else {}
        ),
        "cases": sorted(cases, key=lambda case: (str(case.get("date")), str(case.get("city")))),
    }


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / STATE_FILENAME, state)
    atomic_json(out / REPORT_FILENAME, payload)
    if opened:
        with (out / JOURNAL_FILENAME).open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    summary = payload["summary"]
    historical = payload["historical_reference"]["groups"].get("hotter_rank_3_all", {})
    lines = [
        "# WeatherBuck: верхний край",
        "",
        "Отдельное бумажное исследование. Исходный WeatherBuck не изменён.",
        "",
        "## Новая независимая выборка",
        "",
        f"- случаев: `{summary['prospective_cases']}`",
        f"- официально закрыто: `{summary['officially_closed']}`",
        f"- побед / поражений: `{summary['wins']} / {summary['losses']}`",
        f"- результат после расходов: `${summary['pnl_after_costs_usd']}`",
        f"- без крупнейшего победителя: `${summary['pnl_without_largest_winner_usd']}`",
        "",
        "## Историческая справка — не смешивается с новой выборкой",
        "",
        f"- случаев: `{historical.get('cases', 0)}`",
        f"- результат после расходов: `${historical.get('pnl_after_costs_usd', 0)}`",
        f"- без крупнейшего победителя: `${historical.get('pnl_without_largest_winner_usd', 0)}`",
        "",
        f"- правило: {payload['policy_ru']}",
        "- безопасность: только бумага; рабочие сделки, Telegram, риск и заявки не используются.",
        "",
    ]
    atomic_text(out / "WEATHERBUCK_UPPER_EDGE.md", "\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    source = read_json(args.outputs / SOURCE_FILENAME)
    prior = read_json(args.outputs / STATE_FILENAME)
    state, opened, observations = build(source, prior)
    payload = report(state, source, opened, observations)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
