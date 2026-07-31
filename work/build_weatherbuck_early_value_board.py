#!/usr/bin/env python3
"""Explain and track every early model-vs-market WeatherBuck opportunity.

This board does not open positions and does not influence Telegram, live,
risk, orders, or any strategy gate.  It joins existing EdgeLab paper entries
with WeatherBuck marks and later physical confirmations so an early forecast
cannot disappear between separate research layers.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SCHEMA = "weatherbuck_early_value_board_v3"
DAY_STATE_FILENAME = "weather_day_state_full_shadow.json"


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(value, encoding="utf-8")
    os.replace(incoming, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def edge_trades(payload: dict[str, Any]) -> Iterable[dict[str, Any]]:
    trades = payload.get("trades")
    if not isinstance(trades, dict):
        return []
    return (
        row
        for row in trades.values()
        if isinstance(row, dict)
        and "PROBABILITY_VALUE" in (row.get("hypotheses") or [])
    )


def weatherbuck_lookup(payload: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    cases = payload.get("cases")
    if not isinstance(cases, dict):
        return lookup
    for case in cases.values():
        if not isinstance(case, dict):
            continue
        station = str(case.get("station") or "").upper()
        date = str(case.get("date") or "")
        for leg in case.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            token = str(leg.get("token_id") or "")
            if station and date and token:
                lookup[(station, date, token)] = {"case": case, "leg": leg}
    return lookup


def physical_confirmation_lookup(
    payload: dict[str, Any],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for position in payload.get("positions") or []:
        if not isinstance(position, dict):
            continue
        confirmation = position.get("physical_confirmation")
        if not isinstance(confirmation, dict) or confirmation.get("confirmed") is not True:
            lanes = position.get("exit_lanes")
            lane = lanes.get("physical_confirmation") if isinstance(lanes, dict) else None
            confirmation = lane.get("physical_confirmation") if isinstance(lane, dict) else None
        if not isinstance(confirmation, dict) or confirmation.get("confirmed") is not True:
            continue
        station = str(
            confirmation.get("settlement_station")
            or position.get("settlement_station")
            or ""
        ).upper()
        date = str(position.get("market_date") or "")
        bucket = str(position.get("bucket") or "")
        if station and date and bucket:
            lookup[(station, date, bucket)] = confirmation
    return lookup


def market_timing_lookup(
    payload: dict[str, Any],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    quotes_by_token = payload.get("quotes_by_token")
    frozen = payload.get("first_sustained_repricing_by_token")
    quotes_by_token = quotes_by_token if isinstance(quotes_by_token, dict) else {}
    frozen = frozen if isinstance(frozen, dict) else {}
    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    keys = set(quotes_by_token) | set(frozen)
    for raw_key in keys:
        parts = str(raw_key).split("|", 2)
        if len(parts) != 3:
            continue
        station, date, token = parts
        quotes = quotes_by_token.get(raw_key)
        quotes = [row for row in quotes or [] if isinstance(row, dict)]
        repricing = frozen.get(raw_key)
        lookup[(station.upper(), date, token)] = {
            "quotes": quotes,
            "first_sustained_repricing": (
                repricing if isinstance(repricing, dict) else None
            ),
        }
    return lookup


def market_ladder_lookup(
    payload: dict[str, Any],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    quotes_by_token = payload.get("quotes_by_token")
    quotes_by_token = quotes_by_token if isinstance(quotes_by_token, dict) else {}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for raw_key, raw_quotes in quotes_by_token.items():
        parts = str(raw_key).split("|", 2)
        if len(parts) != 3:
            continue
        station, date, token = parts
        quotes = [row for row in raw_quotes or [] if isinstance(row, dict)]
        if not quotes:
            continue
        latest = max(
            quotes,
            key=lambda row: str(row.get("captured_at_utc") or ""),
        )
        center = number(latest.get("bucket_c"))
        if center is None:
            continue
        grouped.setdefault((station.upper(), date), []).append(
            {
                "token_id": token,
                "bucket_label": latest.get("bucket_label"),
                "bucket_center_native": center,
                "market_unit": latest.get("market_unit"),
                "latest_quote": latest,
            }
        )
    for rows in grouped.values():
        rows.sort(
            key=lambda row: (
                float(row["bucket_center_native"]),
                str(row.get("token_id") or ""),
            )
        )
    return grouped


def adjacent_ladder(
    station: str,
    date: str,
    token: str,
    bucket: str,
    model_context: dict[str, Any],
    ladders: dict[tuple[str, str], list[dict[str, Any]]],
    timing: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    ladder = ladders.get((station, date), [])
    current_index = next(
        (
            index
            for index, row in enumerate(ladder)
            if str(row.get("token_id") or "") == token
        ),
        None,
    )
    if current_index is None:
        bucket_number = number(bucket)
        if bucket_number is not None:
            current_index = next(
                (
                    index
                    for index, row in enumerate(ladder)
                    if number(row.get("bucket_center_native")) == bucket_number
                ),
                None,
            )

    unit = str(model_context.get("market_unit") or "").upper()
    if unit not in {"C", "F"} and current_index is not None:
        unit = str(ladder[current_index].get("market_unit") or "").upper()
    if unit not in {"C", "F"}:
        unit = None

    baskets: list[dict[str, Any]] = []
    if current_index is not None:
        for offset, role in ((0, "current"), (1, "plus_1_step"), (2, "plus_2_steps")):
            index = current_index + offset
            if index >= len(ladder):
                continue
            item = ladder[index]
            item_token = str(item.get("token_id") or "")
            baskets.append(
                {
                    "role": role,
                    "step_offset": offset,
                    "token_id": item_token,
                    "bucket_label": item.get("bucket_label"),
                    "bucket_center_native": item.get("bucket_center_native"),
                    "market_unit": unit,
                    "latest_quote": item.get("latest_quote"),
                    "timeline": market_timeline(
                        timing.get((station, date, item_token), {})
                    ),
                    "selected_entry_token": item_token == token,
                }
            )

    step_sizes = []
    for left, right in zip(baskets, baskets[1:]):
        a = number(left.get("bucket_center_native"))
        b = number(right.get("bucket_center_native"))
        if a is not None and b is not None:
            step_sizes.append(round(b - a, 8))
    return {
        "status": "joined" if baskets else "missing",
        "market_unit": unit,
        "native_step_sizes": step_sizes,
        "interpretation": (
            "plus_1_step and plus_2_steps follow the actual market ladder; "
            "for native Fahrenheit markets a step is commonly 2°F, not 1°C"
        ),
        "baskets": baskets,
    }


def market_timeline(
    timing: dict[str, Any],
) -> dict[str, Any]:
    quotes = timing.get("quotes")
    quotes = quotes if isinstance(quotes, list) else []
    quotes = sorted(quotes, key=lambda row: str(row.get("captured_at_utc") or ""))
    asks = [
        value
        for row in quotes
        if (value := number(row.get("best_ask"))) is not None
    ]
    bids = [
        value
        for row in quotes
        if (value := number(row.get("best_bid"))) is not None
    ]

    def low_window(threshold: float) -> dict[str, Any] | None:
        selected = [
            row
            for row in quotes
            if (number(row.get("best_ask")) is not None)
            and float(row["best_ask"]) <= threshold
        ]
        if not selected:
            return None
        return {
            "threshold": threshold,
            "observations": len(selected),
            "first_at_utc": selected[0].get("captured_at_utc"),
            "last_at_utc": selected[-1].get("captured_at_utc"),
            "note": (
                "raw observed window; gaps between captures are not assumed "
                "to have the same price"
            ),
        }

    return {
        "quote_count": len(quotes),
        "first_quote_at_utc": quotes[0].get("captured_at_utc") if quotes else None,
        "last_quote_at_utc": quotes[-1].get("captured_at_utc") if quotes else None,
        "min_best_ask": min(asks) if asks else None,
        "max_best_bid": max(bids) if bids else None,
        "under_5c_observed_window": low_window(0.05),
        "under_10c_observed_window": low_window(0.10),
        "first_sustained_repricing": timing.get("first_sustained_repricing"),
        "limitations": (
            "order-book captures only; chart last-trade price and missing intervals "
            "are not reconstructed"
        ),
    }


def bucket_aliases(value: Any) -> set[str]:
    text = str(value or "")
    aliases = {text}
    parsed = number(value)
    if parsed is not None:
        aliases.add(str(parsed))
        if parsed.is_integer():
            aliases.add(str(int(parsed)))
    return aliases


def model_explanation(trade: dict[str, Any]) -> dict[str, Any]:
    context = trade.get("entry_model_context")
    context = context if isinstance(context, dict) else {}
    evidence = context.get("weather_source_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    probability = number(trade.get("entry_model_probability"))
    price = number(trade.get("entry_avg_ask"))
    implied = number(trade.get("entry_market_normalized_probability"))
    return {
        "model_values_c": context.get("model_values_c") or [],
        "model_center_c": number(context.get("model_center_c")),
        "model_spread_c": number(context.get("model_spread_c")),
        "model_snapshot": context.get("model_snapshot") or [],
        "model_family_contract": context.get("model_family_contract") or {},
        "bucket_probability": probability,
        "entry_ask": price,
        "market_normalized_probability": implied,
        "probability_minus_ask": (
            None if probability is None or price is None else round(probability - price, 8)
        ),
        "probability_to_price_ratio": (
            None if probability is None or price in (None, 0.0) else round(probability / price, 4)
        ),
        "forecast_stage": (
            "day_of_weather_confirmed"
            if evidence.get("date_aligned") is True and evidence.get("fresh") is True
            else "forecast_only_before_target_weather"
        ),
        "entry_weather_evidence": evidence,
        "method": (
            "fresh Herbie/IFS/AIFS Tmax values form a normal distribution; "
            "the probability is the distribution mass inside the exact bucket interval"
        ),
        "snapshot_at_utc": context.get("snapshot_at_utc")
        or trade.get("opened_at_utc"),
    }


def market_temperature_to_c(value: Any, unit: Any) -> float | None:
    parsed = number(value)
    if parsed is None:
        return None
    return (parsed - 32.0) * 5.0 / 9.0 if str(unit or "").upper() == "F" else parsed


def latest_model_context_lookup(
    trades: Iterable[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Keep the newest available model snapshot for every station and date."""
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    timestamps: dict[tuple[str, str], str] = {}
    for trade in trades:
        station = str(trade.get("station") or "").upper()
        date = str(trade.get("market_date") or trade.get("date") or "")
        context = trade.get("entry_model_context")
        context = context if isinstance(context, dict) else {}
        captured = str(
            context.get("snapshot_at_utc")
            or trade.get("opened_at_utc")
            or ""
        )
        key = (station, date)
        if not station or not date or not context:
            continue
        if key not in lookup or captured > timestamps.get(key, ""):
            lookup[key] = context
            timestamps[key] = captured
    return lookup


def live_model_context_lookup(
    payload: dict[str, Any],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Extract the current per-city model snapshot from the shared day state.

    The day-state file is refreshed independently of paper entries.  Using it
    here prevents the latest WeatherBuck recheck from depending on another
    paper position having opened for the same city and date.
    """
    rows = payload.get("stations")
    rows = rows if isinstance(rows, dict) else payload
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for raw_station, raw_state in rows.items():
        if not isinstance(raw_state, dict):
            continue
        station = str(raw_station or raw_state.get("station") or "").upper()
        base_date = str(raw_state.get("date") or "")
        captured = str(raw_state.get("model_cycle_updated_at") or "")
        if not station or not base_date or not captured:
            continue
        try:
            parsed_base_date = datetime.strptime(base_date, "%Y-%m-%d").date()
        except ValueError:
            continue

        by_day = raw_state.get("model_maxes_by_day")
        by_day = by_day if isinstance(by_day, dict) else {}
        day_models: dict[int, dict[str, Any]] = {}
        for raw_offset, raw_models in by_day.items():
            try:
                offset = int(raw_offset)
            except (TypeError, ValueError):
                continue
            if offset < 0 or not isinstance(raw_models, dict):
                continue
            day_models[offset] = raw_models

        current_models = raw_state.get("model_maxes")
        if isinstance(current_models, dict):
            day_models[0] = current_models
        tomorrow_models = raw_state.get("model_maxes_tomorrow")
        if isinstance(tomorrow_models, dict) and 1 not in day_models:
            day_models[1] = tomorrow_models

        qc = raw_state.get("last_source_qc_info")
        qc = qc if isinstance(qc, dict) else {}
        for offset, raw_models in day_models.items():
            snapshot = [
                {"model": str(name), "value_c": value}
                for name, raw_value in sorted(raw_models.items())
                if (value := number(raw_value)) is not None
            ]
            values = [float(row["value_c"]) for row in snapshot]
            if not values:
                continue
            market_date = (parsed_base_date + timedelta(days=offset)).isoformat()
            center = (
                number(raw_state.get("model_max_avg"))
                if offset == 0
                else None
            )
            spread = (
                number(raw_state.get("model_max_range"))
                if offset == 0
                else None
            )
            lookup[(station, market_date)] = {
                "snapshot_at_utc": captured,
                "model_values_c": values,
                "model_center_c": (
                    center if center is not None else sum(values) / len(values)
                ),
                "model_spread_c": (
                    spread if spread is not None else max(values) - min(values)
                ),
                "model_snapshot": snapshot,
                "model_family_contract": {
                    "source": DAY_STATE_FILENAME,
                    "model_names": [row["model"] for row in snapshot],
                    "model_count": len(snapshot),
                    "source_quality_grade": qc.get("source_quality_grade"),
                    "forecast_day_offset": offset,
                },
                "weather_source_evidence": {
                    "source": DAY_STATE_FILENAME,
                    "date_aligned": True,
                    "freshness_checked_downstream": True,
                    "forecast_day_offset": offset,
                },
                "model_source": "live_day_state",
            }
    return lookup


def merge_latest_model_contexts(
    historical: dict[tuple[str, str], dict[str, Any]],
    live: dict[tuple[str, str], dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Prefer the newest timestamp while retaining historical coverage."""
    merged = dict(historical)
    for key, context in live.items():
        current = merged.get(key)
        if not isinstance(current, dict) or str(context.get("snapshot_at_utc") or "") > str(
            current.get("snapshot_at_utc") or ""
        ):
            merged[key] = context
    return merged


def model_candidates_for_context(
    context: dict[str, Any],
    ladder: dict[str, Any],
    *,
    selected_token: str = "",
    selected_entry_ask: float | None = None,
) -> dict[str, Any]:
    """Redistribute one model snapshot over the actual three market baskets."""
    baskets = ladder.get("baskets")
    baskets = baskets if isinstance(baskets, list) else []
    values = [
        parsed
        for value in context.get("model_values_c") or []
        if (parsed := number(value)) is not None
    ]
    unit = ladder.get("market_unit") or context.get("market_unit") or "C"
    centers = [
        market_temperature_to_c(row.get("bucket_center_native"), unit)
        for row in baskets
    ]
    if len(values) < 2 or not baskets or any(value is None for value in centers):
        return {
            "status": "insufficient_model_or_ladder_data",
            "choice_bucket": None,
            "candidates": [],
        }

    clean_centers = [float(value) for value in centers if value is not None]
    mean = sum(values) / len(values)
    sigma = max(0.75, max(values) - min(values), 0.5)
    root2 = math.sqrt(2.0)

    def cdf(value: float) -> float:
        return 0.5 * (1.0 + math.erf((value - mean) / (sigma * root2)))

    candidates: list[dict[str, Any]] = []
    for index, (basket, center) in enumerate(zip(baskets, clean_centers)):
        previous_gap = (
            center - clean_centers[index - 1]
            if index > 0
            else (
                clean_centers[index + 1] - center
                if index + 1 < len(clean_centers)
                else (5.0 / 9.0 if str(unit).upper() == "F" else 1.0)
            )
        )
        next_gap = (
            clean_centers[index + 1] - center
            if index + 1 < len(clean_centers)
            else previous_gap
        )
        low = center - previous_gap / 2.0
        high = center + next_gap / 2.0
        probability = max(0.0, min(1.0, cdf(high) - cdf(low)))
        token = str(basket.get("token_id") or "")
        selected = token == selected_token or (
            not selected_token and basket.get("selected_entry_token") is True
        )
        ask = (
            selected_entry_ask
            if selected and selected_entry_ask is not None
            else number((basket.get("latest_quote") or {}).get("best_ask"))
        )
        candidates.append(
            {
                "role": basket.get("role"),
                "bucket_label": str(basket.get("bucket_label") or ""),
                "bucket_center_native": basket.get("bucket_center_native"),
                "model_probability_proxy": round(probability, 8),
                "price": ask,
                "probability_minus_price": (
                    None if ask is None else round(probability - ask, 8)
                ),
                "selected_entry_token": selected,
            }
        )

    choice = max(
        candidates,
        key=lambda row: (
            number(row.get("model_probability_proxy")) or 0.0,
            -(number(row.get("bucket_center_native")) or 0.0),
        ),
    )
    return {
        "status": "ok",
        "choice_bucket": str(choice.get("bucket_label") or ""),
        "choice_probability": number(choice.get("model_probability_proxy")),
        "candidates": candidates,
        "model_values_c": values,
        "model_center_c": number(context.get("model_center_c"))
        if number(context.get("model_center_c")) is not None
        else round(mean, 8),
        "model_spread_c": number(context.get("model_spread_c"))
        if number(context.get("model_spread_c")) is not None
        else round(max(values) - min(values), 8),
        "snapshot_at_utc": context.get("snapshot_at_utc"),
    }


def three_step_model_comparison(
    trade: dict[str, Any],
    ladder: dict[str, Any],
) -> dict[str, Any]:
    baskets = ladder.get("baskets")
    baskets = baskets if isinstance(baskets, list) else []
    context = trade.get("entry_model_context")
    context = context if isinstance(context, dict) else {}
    ranked = model_candidates_for_context(
        context,
        ladder,
        selected_token=str(trade.get("token_id") or ""),
        selected_entry_ask=number(trade.get("entry_avg_ask")),
    )
    if ranked.get("status") != "ok":
        return {
            "status": "insufficient_model_or_ladder_data",
            "old_selected_bucket": str(
                trade.get("bucket_label") or trade.get("bucket") or ""
            ),
            "new_model_choice_bucket": None,
            "changed_from_old": None,
            "candidates": [],
            "decision_influence": False,
        }

    candidates = ranked["candidates"]
    for candidate in candidates:
        selected = candidate.pop("selected_entry_token", False)
        candidate["price_evidence"] = (
            "original_executable_entry"
            if selected
            else "latest_observation_not_original_entry"
        )
        candidate["selected_by_old_weatherbuck"] = selected
    old_bucket = str(trade.get("bucket_label") or trade.get("bucket") or "")
    new_bucket = str(ranked.get("choice_bucket") or "")
    new_role = next(
        (
            row.get("role")
            for row in candidates
            if str(row.get("bucket_label") or "") == new_bucket
        ),
        None,
    )
    selected_probability = number(trade.get("entry_model_probability"))
    selected_ask = number(trade.get("entry_avg_ask"))
    direct_bottom_value_visible = bool(
        selected_probability is not None
        and selected_ask is not None
        and selected_probability >= 0.15
        and selected_ask <= 0.05
        and selected_probability - selected_ask >= 0.10
        and number(trade.get("entry_ask_depth_usd")) is not None
    )
    return {
        "status": "model_ranking_only_adjacent_entry_prices_not_backfilled",
        "old_selected_bucket": old_bucket,
        "new_model_choice_bucket": new_bucket,
        "new_model_choice_role": new_role,
        "changed_from_old": new_bucket not in bucket_aliases(old_bucket),
        "higher_step_preferred_by_model": new_role
        in {"plus_1_step", "plus_2_steps"},
        "direct_bottom_value_visible": direct_bottom_value_visible,
        "original_entry_depth_usd": number(trade.get("entry_ask_depth_usd")),
        "candidates": candidates,
        "method": (
            "same entry-time model values are redistributed across the selected "
            "market basket and the next two actual market steps; adjacent prices "
            "remain observational unless an entry-time executable book is stored"
        ),
        "decision_influence": False,
    }


def make_row(
    trade: dict[str, Any],
    wb: dict[tuple[str, str, str], dict[str, Any]],
    confirmations: dict[tuple[str, str, str], dict[str, Any]],
    market_timing: dict[tuple[str, str, str], dict[str, Any]],
    market_ladders: dict[tuple[str, str], list[dict[str, Any]]],
    latest_models: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    station = str(trade.get("station") or "").upper()
    date = str(trade.get("market_date") or trade.get("date") or "")
    token = str(trade.get("token_id") or "")
    bucket = str(trade.get("bucket_label") or trade.get("bucket") or "")
    joined = wb.get((station, date, token), {})
    timing = market_timing.get((station, date, token), {})
    case = joined.get("case") if isinstance(joined.get("case"), dict) else {}
    leg = joined.get("leg") if isinstance(joined.get("leg"), dict) else {}

    confirmation = {}
    for alias in bucket_aliases(bucket):
        candidate = confirmations.get((station, date, alias))
        if isinstance(candidate, dict):
            confirmation = candidate
            break

    latest = number(trade.get("latest_executable_pnl_usd"))
    best = number(trade.get("best_executable_pnl_usd"))
    if number(case.get("dynamic_mark_pnl_usd")) is not None:
        latest = number(case.get("dynamic_mark_pnl_usd"))
    if (
        number(leg.get("peak_net_proceeds_usd")) is not None
        and number(case.get("entry_total_cost_usd")) is not None
    ):
        best = round(
            float(leg["peak_net_proceeds_usd"])
            - float(case["entry_total_cost_usd"]),
            8,
        )

    explanation = model_explanation(trade)
    context = trade.get("entry_model_context")
    context = context if isinstance(context, dict) else {}
    ladder = adjacent_ladder(
        station,
        date,
        token,
        bucket,
        context,
        market_ladders,
        market_timing,
    )
    comparison = three_step_model_comparison(trade, ladder)
    latest_context = latest_models.get((station, date), context)
    latest_ranking = model_candidates_for_context(
        latest_context,
        ladder,
        selected_token=token,
    )
    selected_latest = next(
        (
            row
            for row in latest_ranking.get("candidates") or []
            if row.get("selected_entry_token") is True
        ),
        {},
    )
    early_center = number(context.get("model_center_c"))
    latest_center = number(latest_ranking.get("model_center_c"))
    early_choice = str(comparison.get("new_model_choice_bucket") or bucket)
    latest_choice = str(latest_ranking.get("choice_bucket") or "")
    revision = {
        **latest_ranking,
        "early_snapshot_at_utc": context.get("snapshot_at_utc")
        or trade.get("opened_at_utc"),
        "latest_snapshot_at_utc": latest_context.get("snapshot_at_utc"),
        "early_choice_bucket": early_choice,
        "latest_choice_bucket": latest_choice or None,
        "selected_bucket": bucket,
        "selected_bucket_latest_probability": number(
            selected_latest.get("model_probability_proxy")
        ),
        "leader_changed": bool(
            latest_choice and latest_choice not in bucket_aliases(early_choice)
        ),
        "selected_bucket_still_leader": bool(
            latest_choice and latest_choice in bucket_aliases(bucket)
        ),
        "center_shift_c": (
            None
            if early_center is None or latest_center is None
            else round(latest_center - early_center, 8)
        ),
        "decision_influence": False,
    }
    probability = number(trade.get("entry_model_probability")) or 0.0
    ask = number(trade.get("entry_avg_ask")) or 0.0
    edge = number(trade.get("entry_model_edge")) or 0.0
    priority = (
        "strong_early_value"
        if probability >= 0.15 and ask <= 0.05 and edge >= 0.10
        else "early_value_observation"
    )
    return {
        "opportunity_id": trade.get("opportunity_id"),
        "station": station,
        "city": trade.get("city"),
        "event_url": trade.get("event_url") or trade.get("market_url"),
        "market_date": date,
        "bucket": bucket,
        "opened_at_utc": trade.get("opened_at_utc"),
        "paper_stake_usd": number(trade.get("paper_stake_usd")),
        "entry_ask_depth_usd": number(trade.get("entry_ask_depth_usd")),
        "priority": priority,
        "model_explanation": explanation,
        "latest_executable_pnl_usd": latest,
        "best_executable_pnl_usd": best,
        "settlement_status": case.get("settlement_status"),
        "settlement_pnl_usd": number(case.get("hold_settlement_pnl_usd")),
        "official_token_payout": (
            number((case.get("settlement_token_prices") or {}).get(token))
            if case.get("settlement_status") == "SETTLED"
            and isinstance(case.get("settlement_token_prices"), dict)
            else None
        ),
        "physical_confirmation": confirmation or None,
        "physically_confirmed_later": bool(confirmation),
        "market_timeline": market_timeline(timing),
        "current_plus_1_plus_2_ladder": ladder,
        "old_vs_three_step_comparison": comparison,
        "early_vs_latest_model": revision,
        "source_layers": {
            "early_entry": "EdgeLab/WeatherBuck probability value",
            "latest_model_source": latest_context.get("model_source")
            or "historical_paper_entry",
            "weatherbuck_case_joined": bool(joined),
            "physical_confirmation_joined": bool(confirmation),
            "market_timeline_joined": bool(timing),
            "adjacent_ladder_joined": ladder.get("status") == "joined",
        },
        "paper_only": True,
        "decision_influence": False,
        "telegram_allowed": False,
        "live_trading_allowed": False,
    }


def build(
    edge_payload: dict[str, Any],
    weatherbuck_payload: dict[str, Any],
    flip_payload: dict[str, Any],
    market_timing_payload: dict[str, Any] | None = None,
    day_state_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    wb = weatherbuck_lookup(weatherbuck_payload)
    confirmations = physical_confirmation_lookup(flip_payload)
    timing = market_timing_lookup(market_timing_payload or {})
    ladders = market_ladder_lookup(market_timing_payload or {})
    trades = list(edge_trades(edge_payload))
    latest_models = merge_latest_model_contexts(
        latest_model_context_lookup(trades),
        live_model_context_lookup(day_state_payload or {}),
    )
    rows = [
        make_row(trade, wb, confirmations, timing, ladders, latest_models)
        for trade in trades
    ]
    rows.sort(
        key=lambda row: (
            row["priority"] != "strong_early_value",
            -(number(row["model_explanation"].get("probability_minus_ask")) or 0.0),
            str(row.get("opened_at_utc") or ""),
        )
    )
    strong = [row for row in rows if row["priority"] == "strong_early_value"]
    confirmed = [row for row in rows if row.get("physically_confirmed_later")]
    settled = [row for row in rows if row.get("settlement_status") == "SETTLED"]
    timed = [
        row
        for row in rows
        if row.get("source_layers", {}).get("market_timeline_joined")
    ]
    repriced = [
        row
        for row in rows
        if row.get("market_timeline", {}).get("first_sustained_repricing")
    ]
    ladder_joined = [
        row
        for row in rows
        if row.get("source_layers", {}).get("adjacent_ladder_joined")
    ]
    ladder_complete = [
        row
        for row in rows
        if len(row.get("current_plus_1_plus_2_ladder", {}).get("baskets") or []) == 3
    ]
    compared = [
        row
        for row in rows
        if row.get("old_vs_three_step_comparison", {}).get("new_model_choice_bucket")
    ]
    changed = [
        row
        for row in compared
        if row.get("old_vs_three_step_comparison", {}).get("changed_from_old") is True
    ]
    direct_bottom_value = [
        row
        for row in compared
        if row.get("old_vs_three_step_comparison", {}).get(
            "direct_bottom_value_visible"
        )
        is True
    ]
    live_rechecks = [
        row
        for row in rows
        if row.get("source_layers", {}).get("latest_model_source")
        == "live_day_state"
    ]
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "summary": {
            "early_value_observations": len(rows),
            "strong_early_value_observations": len(strong),
            "later_physically_confirmed": len(confirmed),
            "officially_settled": len(settled),
            "market_timelines_joined": len(timed),
            "first_sustained_repricings_joined": len(repriced),
            "adjacent_ladders_joined": len(ladder_joined),
            "complete_current_plus_1_plus_2_ladders": len(ladder_complete),
            "old_vs_three_step_compared": len(compared),
            "three_step_model_choice_changed": len(changed),
            "direct_bottom_value_visible": len(direct_bottom_value),
            "live_model_rechecks_joined": len(live_rechecks),
            "latest_executable_pnl_usd": round(
                sum(number(row.get("latest_executable_pnl_usd")) or 0.0 for row in rows),
                6,
            ),
            "safety": (
                "report only; no new positions, no filters, no Telegram, "
                "no live/risk/order changes"
            ),
        },
        "rows": rows,
    }


def render(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# WeatherBuck: ранняя ценность модели",
        "",
        "Все ранние расхождения модели и рынка сохраняются. "
        "Сильная метка меняет только приоритет отчёта, а не разрешает сделку.",
        "",
        f"- наблюдений: `{summary['early_value_observations']}`",
        f"- сильных ранних расхождений: `{summary['strong_early_value_observations']}`",
        f"- позже подтверждены погодой: `{summary['later_physically_confirmed']}`",
        f"- официально рассчитаны: `{summary['officially_settled']}`",
        f"- связаны со шкалой исполнимого стакана: `{summary['market_timelines_joined']}`",
        f"- найдено устойчивых движений после наблюдения: `{summary['first_sustained_repricings_joined']}`",
        f"- связаны с соседними ступенями: `{summary['adjacent_ladders_joined']}`",
        f"- полная тройка текущая/+1/+2: `{summary['complete_current_plus_1_plus_2_ladders']}`",
        f"- старый выбор сравнен с тройкой: `{summary['old_vs_three_step_compared']}`",
        f"- тройка предложила соседнюю корзину: `{summary['three_step_model_choice_changed']}`",
        f"- дешёвая ранняя ценность видна: `{summary['direct_bottom_value_visible']}`",
        f"- текущая исполнимая оценка, не итог: `${summary['latest_executable_pnl_usd']}`",
        f"- безопасность: `{summary['safety']}`",
        "",
        "| Город/дата | Корзина | Модель | Ask | Во сколько раз | Стадия | Погода подтвердила | Текущая оценка |",
        "|---|---:|---:|---:|---:|---|---|---:|",
    ]
    for row in payload["rows"]:
        model = row["model_explanation"]
        lines.append(
            f"| {row.get('city')} {row.get('market_date')} | {row.get('bucket')} | "
            f"{100.0 * (number(model.get('bucket_probability')) or 0.0):.1f}% | "
            f"{100.0 * (number(model.get('entry_ask')) or 0.0):.2f}¢ | "
            f"{number(model.get('probability_to_price_ratio')) or 0.0:.1f}× | "
            f"{model.get('forecast_stage')} | "
            f"{'да' if row.get('physically_confirmed_later') else 'нет/ожидается'} | "
            f"{number(row.get('latest_executable_pnl_usd')) or 0.0:.2f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    payload = build(
        read_json(args.outputs / "edge_lab_state.json"),
        read_json(args.outputs / "weatherbuck_state.json"),
        # The full contract state is close to 200 MB on the VPS and contains
        # detailed book timelines that this report does not need.  The compact
        # learning export preserves positions and physical confirmations.
        read_json(args.outputs / "FLIP_PAPER_LEARNING_POSITIONS.json"),
        read_json(args.outputs / "peak_timing_shadow_v2" / "market_cache.json"),
        read_json(args.outputs / DAY_STATE_FILENAME),
    )
    atomic_json(args.outputs / "WEATHERBUCK_EARLY_VALUE.json", payload)
    atomic_text(args.outputs / "WEATHERBUCK_EARLY_VALUE.md", render(payload))
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
