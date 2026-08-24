#!/usr/bin/env python3
"""Read-only audit of legacy cheap exact-next paper positions.

The audit intentionally separates three facts which are easy to conflate:

* the next physical step was observed/reached;
* the exact-next contract was the final winning bucket;
* the legacy paper position made money after recorded entry costs.

It never reconstructs a missing entry generation and never substitutes a
later book for the causal entry book.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import json
import math
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo


LEGACY_STRATEGIES = {"PRE_HIT_NEXT_YES", "EXPERIMENTAL_PRE_HIT_NEXT_YES"}
SECTIONS = ("active_positions", "closed_positions", "quarantined_positions")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def as_rows(value: object) -> list[dict]:
    if isinstance(value, dict):
        return [row for row in value.values() if isinstance(row, dict)]
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    return []


def number(value: object) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def exact_final_outcome(position: dict, state_section: str) -> bool | None:
    """Keep unresolved positions unknown instead of coercing missing payout to False."""
    if state_section != "closed_positions":
        return None
    return number(position.get("token_payout")) == 1.0


def wilson(successes: int, total: int, z: float = 1.959963984540054) -> list[float] | None:
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def poisson_binomial_upper_tail(probabilities: list[float], observed: int) -> float:
    distribution = [1.0] + [0.0] * len(probabilities)
    for probability in probabilities:
        for count in range(len(probabilities), 0, -1):
            distribution[count] = (
                distribution[count] * (1 - probability)
                + distribution[count - 1] * probability
            )
        distribution[0] *= 1 - probability
    return sum(distribution[observed:])


def price_band(price: float) -> str:
    if price <= 0.10:
        return "≤10¢"
    if price <= 0.20:
        return "10–20¢"
    if price <= 0.30:
        return "20–30¢"
    if price <= 0.40:
        return "30–40¢"
    return ">40¢"


def time_band(hour: int | None) -> str:
    if hour is None:
        return "нет причинного времени"
    if hour < 6:
        return "00–06"
    if hour < 10:
        return "06–10"
    if hour < 14:
        return "10–14"
    if hour < 18:
        return "14–18"
    return "18–24"


def wind_band(speed: float | None) -> str:
    if speed is None:
        return "нет ветра"
    if speed < 5:
        return "<5 kt"
    if speed < 10:
        return "5–10 kt"
    if speed < 15:
        return "10–15 kt"
    return "≥15 kt"


def margin_band(margin: float | None) -> str:
    if margin is None:
        return "нет прогноза"
    if margin <= 0:
        return "≤0°C"
    if margin <= 1:
        return "0–1°C"
    if margin <= 2:
        return "1–2°C"
    return ">2°C"


def transition_trend(event: dict) -> tuple[str, float | None]:
    aviation = (event.get("weather") or {}).get("aviation_context") or {}
    evidence = aviation.get("station_day_high_water_evidence") or {}
    rows = evidence.get("recent_observations_c") or []
    native_scale = 1.0
    temperature_key = "temp_c"
    if len(rows) < 2:
        receipt = (event.get("weather") or {}).get(
            "wu_intraday_settlement_station_observation"
        ) or {}
        rows = receipt.get("normalized_observations") or []
        temperature_key = "temp_native"
        if receipt.get("native_unit") == "F":
            native_scale = 5.0 / 9.0
    if len(rows) < 2:
        return "нет тренда", None
    left, right = rows[-2], rows[-1]
    a, b = number(left.get(temperature_key)), number(right.get(temperature_key))
    try:
        ta = datetime.fromisoformat(left["observed_at_utc"])
        tb = datetime.fromisoformat(right["observed_at_utc"])
        hours = (tb - ta).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        hours = 0.0
    if a is None or b is None:
        return "нет тренда", None
    delta = (b - a) * native_scale
    trend = "рост" if delta > 0 else "снижение" if delta < 0 else "плато"
    return trend, delta / hours if hours > 0 else None


def local_hour(position: dict, event: dict) -> int | None:
    receipt = (event.get("weather") or {}).get("wu_intraday_settlement_station_observation") or {}
    timezone_name = receipt.get("timezone")
    opened = position.get("opened_at_utc")
    if not opened:
        return None
    if timezone_name:
        try:
            return datetime.fromisoformat(opened).astimezone(ZoneInfo(timezone_name)).hour
        except (ValueError, TypeError, KeyError):
            pass
    observations = receipt.get("normalized_observations") or []
    if observations:
        latest = observations[-1]
        try:
            observed_utc = datetime.fromisoformat(latest["observed_at_utc"])
            observed_local = datetime.fromisoformat(latest["observed_at_local"])
            decision_utc = datetime.fromisoformat(opened)
            return (observed_local + (decision_utc - observed_utc)).hour
        except (KeyError, TypeError, ValueError):
            pass
    return None


def summarize(rows: list[dict]) -> dict:
    closed = [row for row in rows if row["state_section"] == "closed_positions"]
    exact = [int(row["exact_final_win"]) for row in closed]
    physical = [int(row["physical_next_reached"]) for row in closed]
    asks = [row["entry_average_ask"] for row in closed]
    model = [row["weather_probability"] for row in closed]
    pnl = [row["realized_pnl_usd"] for row in closed]
    costs = [row["entry_total_cost_usd"] for row in closed]
    result = {
        "all_station_days": len(rows),
        "closed_station_days": len(closed),
        "active_station_days": sum(row["state_section"] == "active_positions" for row in rows),
        "quarantined_station_days": sum(row["state_section"] == "quarantined_positions" for row in rows),
    }
    if not closed:
        return result
    successes = sum(exact)
    result.update({
        "physical_next_reached": sum(physical),
        "physical_next_reached_rate": mean(physical),
        "exact_final_wins": successes,
        "exact_final_win_rate": mean(exact),
        "exact_final_win_rate_wilson_95": wilson(successes, len(closed)),
        "average_executable_entry_price": mean(asks),
        "market_expected_exact_wins": sum(asks),
        "actual_minus_market_implied": mean(exact) - mean(asks),
        "poisson_binomial_upper_tail": poisson_binomial_upper_tail(asks, successes),
        "model_average_probability": mean(model),
        "market_brier": mean([(ask - outcome) ** 2 for ask, outcome in zip(asks, exact)]),
        "model_brier": mean([(probability - outcome) ** 2 for probability, outcome in zip(model, exact)]),
        "wins_losses": [sum(value > 0 for value in pnl), sum(value < 0 for value in pnl)],
        "invested_capital_usd": sum(costs),
        "total_realized_pnl_usd": sum(pnl),
        "roi": sum(pnl) / sum(costs) if sum(costs) else None,
    })
    ordered = sorted(closed, key=lambda row: row.get("settled_at_utc") or "")
    cumulative = peak = drawdown = 0.0
    for row in ordered:
        cumulative += row["realized_pnl_usd"]
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    positive = sorted((value for value in pnl if value > 0), reverse=True)
    result["maximum_drawdown_usd"] = drawdown
    result["pnl_without_largest_winner_usd"] = sum(pnl) - (positive[0] if positive else 0.0)
    result["pnl_without_two_largest_winners_usd"] = sum(pnl) - sum(positive[:2])
    result["largest_winner_share_of_positive_pnl"] = (
        positive[0] / sum(positive) if positive else None
    )
    result["top_three_winner_share_of_positive_pnl"] = (
        sum(positive[:3]) / sum(positive) if positive else None
    )
    return result


def grouped(rows: list[dict], key: str) -> dict[str, dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[str(row.get(key))].append(row)
    return {name: summarize(values) for name, values in sorted(groups.items())}


def load_transition(path: Path | None) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = defaultdict(list)
    if path is None or not path.exists():
        return result
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("status") == "SCORED":
            result[f"{row.get('station')}|{row.get('market_date')}"] .append(row)
    return result


def audit(args: argparse.Namespace) -> dict:
    state = read_json(args.state)
    closeout_raw = read_json(args.closeouts).get("passports") or {}
    closeouts = {
        (row.get("station"), row.get("market_date")): row
        for row in as_rows(closeout_raw)
        if row.get("status") == "PROVEN"
    }
    archives: dict[str, dict] = {}
    for path in args.archives.glob("*.json.gz"):
        with gzip.open(path, "rt") as handle:
            payload = json.load(handle)
        archives[str(payload.get("capture_generation_id"))] = payload

    positions: list[dict] = []
    for section in SECTIONS:
        for raw in as_rows(state.get(section)):
            if raw.get("strategy") in LEGACY_STRATEGIES:
                positions.append({**raw, "state_section": section})

    reason_codes: Counter[str] = Counter()
    rows: list[dict] = []
    for position in positions:
        generation = str(position.get("entry_capture_generation_id") or "")
        archive = archives.get(generation)
        if archive is None:
            reason_codes["ENTRY_ARCHIVE_MISSING"] += 1
            continue
        matches = [
            event for event in archive.get("events") or []
            if event.get("icao") == position.get("station")
            and event.get("local_date") == position.get("market_date")
        ]
        if len(matches) != 1:
            reason_codes[f"ENTRY_EVENT_MATCH_COUNT_{len(matches)}"] += 1
            continue
        event = matches[0]
        roles = event.get("ladder_roles") or {}
        current = roles.get("current_yes") or {}
        target = roles.get("higher_step_1_yes") or {}
        if str(target.get("token_id") or "") != str(position.get("token_id") or ""):
            reason_codes["EXACT_NEXT_TOKEN_MISMATCH"] += 1
            continue
        closeout = closeouts.get((position.get("station"), position.get("market_date")))
        official_max_c = number(closeout.get("official_daily_max_c")) if closeout else None
        lower_bound_c = number((target.get("bucket_interval_c") or {}).get("low"))
        physical_next = (
            official_max_c is not None
            and lower_bound_c is not None
            and official_max_c + 1e-9 >= lower_bound_c
        )
        aviation = (event.get("weather") or {}).get("aviation_context") or {}
        trend, rate = transition_trend(event)
        current_c = number(current.get("bucket_normalized_c"))
        forecast_c = number((event.get("model") or {}).get("mean_true_tmax_c"))
        entry_price = number(position.get("entry_average_ask"))
        probability = number(position.get("weather_probability"))
        if entry_price is None or probability is None:
            reason_codes["ENTRY_ECONOMICS_INCOMPLETE"] += 1
            continue
        row = {
            **position,
            "current_bucket_label": current.get("bucket_label"),
            "target_bucket_label": target.get("bucket_label"),
            "market_unit": event.get("market_unit"),
            "entry_average_ask": entry_price,
            "weather_probability": probability,
            "official_daily_max_c": official_max_c,
            "official_daily_max_market_unit": closeout.get("official_daily_max_market_unit") if closeout else None,
            "physical_next_reached": physical_next if closeout else None,
            "exact_final_win": exact_final_outcome(position, position["state_section"]),
            "trend": trend,
            "heating_rate_c_per_hour": rate,
            "cloud": aviation.get("cloud_cover_category") or "нет облачности",
            "wind_knots": number(aviation.get("wind_speed_knots")),
            "wind_band": wind_band(number(aviation.get("wind_speed_knots"))),
            "forecast_margin_c": forecast_c - current_c if forecast_c is not None and current_c is not None else None,
            "forecast_margin_band": margin_band(forecast_c - current_c if forecast_c is not None and current_c is not None else None),
            "local_hour": local_hour(position, event),
            "time_band": time_band(local_hour(position, event)),
            "price_band": price_band(entry_price),
            "causal_entry_book": {
                "best_bid": target.get("best_bid"),
                "best_ask": target.get("best_ask"),
                "bid_depth_usd": target.get("bid_depth_usd"),
                "ask_depth_usd": target.get("ask_depth_usd"),
                "min_order_size": target.get("order_min_size"),
                "tick_size": target.get("min_tick"),
                "fill_1usd": target.get("fill_1usd"),
                "captured_at_utc": target.get("captured_at_utc"),
            },
        }
        rows.append(row)
        reason_codes["CAUSAL_EXACT_NEXT_PROVEN"] += 1

    transitions = load_transition(args.transition_journal)
    overlaps = []
    for row in rows:
        key = row.get("exposure_key")
        if key not in transitions:
            continue
        comparable = []
        for observation in transitions[key]:
            outputs = {
                output.get("model_role"): output.get("calibrated_p_next")
                for output in observation.get("probability_outputs") or []
            }
            comparable.append({
                "decision_at_utc": observation.get("decision_at_utc"),
                "reached_value": observation.get("reached_value"),
                "target_bucket": (observation.get("exact_next") or {}).get("bucket_label"),
                "target_token_matches_old": str((observation.get("exact_next") or {}).get("token_id")) == str(row.get("token_id")),
                "FULL_CONTROL": outputs.get("FULL_CONTROL"),
                "SIMPLIFIED_SHADOW": outputs.get("SIMPLIFIED_SHADOW"),
            })
        overlaps.append({
            "station_day": key,
            "old_target": row.get("target_bucket_label"),
            "old_entry_price": row.get("entry_average_ask"),
            "old_probability": row.get("weather_probability"),
            "old_exact_final_win": row.get("exact_final_win") if row.get("state_section") == "closed_positions" else None,
            "transition_v2_observations": comparable,
        })

    closed_rows = [row for row in rows if row["state_section"] == "closed_positions"]
    winners = sorted(
        (row for row in closed_rows if row["realized_pnl_usd"] > 0),
        key=lambda row: row["realized_pnl_usd"],
        reverse=True,
    )
    return {
        "schema_version": "cheap_exact_next_edge_audit_v1",
        "safety": {
            "research_only": True,
            "trading_mutations": 0,
            "hindsight_used_for_entry_reconstruction": False,
        },
        "inventory": {
            "legacy_positions": len(positions),
            "independent_station_days": len({row.get("exposure_key") for row in positions}),
            "causal_exact_next_rows": len(rows),
            "reason_codes": dict(reason_codes),
            "date_range": [min((row["market_date"] for row in rows), default=None), max((row["market_date"] for row in rows), default=None)],
        },
        "overall": summarize(rows),
        "by_price": grouped(rows, "price_band"),
        "by_time": grouped(rows, "time_band"),
        "by_trend": grouped(rows, "trend"),
        "by_wind": grouped(rows, "wind_band"),
        "by_cloud": grouped(rows, "cloud"),
        "by_forecast_margin": grouped(rows, "forecast_margin_band"),
        "by_market_unit": grouped(rows, "market_unit"),
        "largest_winners": [
            {
                "station_day": row["exposure_key"],
                "target": row["target_bucket_label"],
                "price": row["entry_average_ask"],
                "pnl_usd": row["realized_pnl_usd"],
            }
            for row in winners
        ],
        "transition_v2_overlap": {
            "station_days": len(overlaps),
            "same_target_token_observations": sum(
                item["target_token_matches_old"]
                for overlap in overlaps
                for item in overlap["transition_v2_observations"]
            ),
            "rows": overlaps,
        },
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--closeouts", type=Path, required=True)
    parser.add_argument("--archives", type=Path, required=True)
    parser.add_argument("--transition-journal", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args)
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
