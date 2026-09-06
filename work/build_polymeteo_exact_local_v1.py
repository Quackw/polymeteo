#!/usr/bin/env python3
"""Local-only forward evaluator for Exact YES and a three-bucket basket.

The evaluator consumes already captured WeatherBuck cases or a normalized
snapshot file.  It performs no network requests and owns no runtime service.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.degree_transition_shadow_contract import taker_fee


CONTRACT_SCHEMA = "polymeteo_exact_local_contract_v1"
SNAPSHOT_SCHEMA = "polymeteo_exact_snapshot_v1"
REPORT_SCHEMA = "polymeteo_exact_local_report_v1"


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def utc(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def validate_contract(contract: Mapping[str, Any]) -> None:
    expected = {
        "schema_version": CONTRACT_SCHEMA,
        "status": "LOCAL_FROZEN_PREDEPLOY",
        "entry_selection": "FIRST_FULLY_ELIGIBLE_SNAPSHOT_PER_STATION_DAY_WINDOW",
        "exit_policy": "OFFICIAL_TOKEN_SETTLEMENT_ONLY",
        "paper_budget_usd_including_fee": 5.0,
        "fee_rate": 0.05,
        "exact_yes_minimum_edge": 0.08,
        "safe_basket_minimum_edge": 0.05,
        "safe_basket_maximum_all_in_price": 0.9,
    }
    for key, value in expected.items():
        if contract.get(key) != value:
            raise ValueError(f"unexpected contract value: {key}")
    if utc(contract.get("frozen_at_utc")) is None:
        raise ValueError("missing frozen_at_utc")
    safety = contract.get("safety") or {}
    required_true = {"paper_only", "shadow_only"}
    required_false = {
        "decision_influence", "main_pnl_influence", "orders_sent",
        "telegram_sent", "live_changed", "risk_changed", "server_units_installed",
    }
    if any(safety.get(key) is not True for key in required_true):
        raise ValueError("unsafe local contract")
    if any(safety.get(key) is not False for key in required_false):
        raise ValueError("unsafe local contract")


def station_registry(manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for station, row in (manifest.get("stations") or {}).items():
        if not isinstance(row, dict):
            continue
        source = row.get("source_status") if isinstance(row.get("source_status"), dict) else {}
        result[str(station).upper()] = {
            "calibration_status": row.get("status"),
            "source_status": source.get("status"),
            "station_timezone": source.get("station_timezone"),
            "calibration_rows": row.get("rows_written"),
        }
    return result


def window_for(
    captured_at: datetime,
    market_date: str,
    station_timezone: str,
    windows: Mapping[str, Any],
) -> str | None:
    try:
        target = date.fromisoformat(market_date)
        local = captured_at.astimezone(ZoneInfo(station_timezone))
    except (ValueError, KeyError):
        return None
    offset = (local.date() - target).days
    hour = local.hour + local.minute / 60.0 + local.second / 3600.0
    for name, rule in windows.items():
        if not isinstance(rule, Mapping):
            continue
        if (
            offset == int(rule.get("day_offset", 99))
            and float(rule.get("local_hour_start", -1)) <= hour < float(rule.get("local_hour_end", -1))
        ):
            return str(name)
    return None


def _case_leg_to_bucket(leg: Mapping[str, Any], captured_at: Any) -> dict[str, Any]:
    passport = leg.get("entry_execution_passport") if isinstance(leg.get("entry_execution_passport"), dict) else {}
    price = number(leg.get("entry_avg_ask")) or number(passport.get("best_ask"))
    depth = number(passport.get("ask_depth_shares"))
    asks = passport.get("asks_top") if isinstance(passport.get("asks_top"), list) else None
    if not asks and price is not None and depth is not None:
        asks = [{"price": price, "size": depth}]
    return {
        "side": str(leg.get("side") or "YES").upper(),
        "token_id": str(leg.get("token_id") or ""),
        "bucket_label": leg.get("bucket"),
        "interval": {
            "low": number(leg.get("interval_low_c")),
            "high": number(leg.get("interval_high_c")),
        },
        "model_probability": number(leg.get("entry_model_probability")),
        "quote": {
            "captured_at_utc": passport.get("captured_at_utc") or captured_at,
            "book_hash": passport.get("book_hash"),
            "order_min_size": passport.get("order_min_size") or 5,
            "asks_top": asks or [],
        },
    }


def adapt_weatherbuck_cases(
    payload: Mapping[str, Any],
    registry: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    snapshots: list[dict[str, Any]] = []
    for case_id, case in (payload.get("cases") or {}).items():
        if not isinstance(case, dict):
            continue
        station = str(case.get("station") or "").upper()
        station_info = registry.get(station) or {}
        captured = case.get("opened_at_utc")
        token_prices = case.get("settlement_token_prices")
        winning_token = None
        if isinstance(token_prices, dict):
            winners = [str(token) for token, price in token_prices.items() if number(price) == 1.0]
            winning_token = winners[0] if len(winners) == 1 else None
        snapshots.append({
            "schema_version": SNAPSHOT_SCHEMA,
            "snapshot_id": str(case_id),
            "source_adapter": "weatherbuck_market_first_case_v1",
            "captured_at_utc": captured,
            "city": case.get("city"),
            "station": station,
            "local_date": case.get("date"),
            "station_timezone": station_info.get("station_timezone"),
            "settlement_identity_status": (
                "PROVEN" if station_info.get("source_status") == "PROVEN" else station_info.get("source_status")
            ),
            "calibration_status": station_info.get("calibration_status"),
            "independent_model_families": case.get("independent_model_families", 2),
            "buckets": [
                _case_leg_to_bucket(leg, captured)
                for leg in case.get("legs") or []
                if isinstance(leg, dict)
            ],
            "official_settlement": {
                "status": case.get("settlement_status"),
                "winning_token_id": winning_token,
                "closed_at_utc": case.get("settled_at_utc"),
            },
        })
    return snapshots


def adapt_atomic_passport(
    payload: Mapping[str, Any],
    registry: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Join an existing calibrated atomic surface to its frozen books."""

    snapshots: list[dict[str, Any]] = []
    generation = str(payload.get("capture_generation_id") or "")
    for event in payload.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        station = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        captured = event.get("captured_at_utc") or payload.get("captured_at_utc")
        station_info = registry.get(station) or {}
        model = event.get("model") if isinstance(event.get("model"), Mapping) else {}
        compatibility = (
            model.get("calibration_compatibility")
            if isinstance(model.get("calibration_compatibility"), Mapping)
            else {}
        )
        surface = (
            event.get("probability_surface")
            if isinstance(event.get("probability_surface"), Mapping)
            else {}
        )
        probabilities = {
            str(row.get("bucket_label") or ""): number(row.get("probability"))
            for row in surface.get("rows") or []
            if isinstance(row, Mapping)
        }
        buckets = []
        for row in event.get("market_ladder") or []:
            if not isinstance(row, Mapping) or str(row.get("side") or "").upper() != "YES":
                continue
            label = str(row.get("bucket_label") or "")
            bounds = row.get("bucket_interval_c") if isinstance(row.get("bucket_interval_c"), Mapping) else {}
            buckets.append({
                "side": "YES",
                "token_id": str(row.get("token_id") or ""),
                "bucket_label": label,
                "interval": {"low": number(bounds.get("low")), "high": number(bounds.get("high"))},
                "model_probability": probabilities.get(label),
                "quote": {
                    "captured_at_utc": row.get("captured_at_utc") or captured,
                    "book_hash": row.get("book_hash"),
                    "order_min_size": row.get("order_min_size"),
                    "asks_top": row.get("asks_top") if isinstance(row.get("asks_top"), list) else [],
                },
            })
        forecast_models = {
            str(value).lower() for value in model.get("forecast_models") or [] if value
        }
        snapshots.append({
            "schema_version": SNAPSHOT_SCHEMA,
            "snapshot_id": "|".join((generation, station, local_date)),
            "source_adapter": "atomic_probability_passport_v1",
            "capture_generation_id": generation,
            "captured_at_utc": captured,
            "city": event.get("city"),
            "station": station,
            "local_date": local_date,
            "station_timezone": station_info.get("station_timezone"),
            "settlement_identity_status": (
                "PROVEN" if station_info.get("source_status") == "PROVEN" else station_info.get("source_status")
            ),
            "calibration_status": (
                "PROVEN"
                if compatibility.get("status") == "PROVEN"
                and surface.get("status") == "available"
                and surface.get("interval_topology") == "complete"
                else "NO_EVIDENCE"
            ),
            "calibration": {
                "method": model.get("calibration_method"),
                "sample_size": model.get("calibration_sample_size"),
                "run_signature": compatibility.get("forecast_run_signature"),
                "source_sha256": model.get("calibration_source_sha256"),
            },
            "independent_model_families": len(forecast_models),
            "model_families": sorted(forecast_models),
            "buckets": buckets,
            "official_settlement": {
                "status": "OPEN",
                "winning_token_id": None,
                "closed_at_utc": None,
            },
        })
    return snapshots


def ask_levels(bucket: Mapping[str, Any]) -> list[dict[str, float]]:
    quote = bucket.get("quote") if isinstance(bucket.get("quote"), Mapping) else {}
    rows = []
    for level in quote.get("asks_top") or []:
        if not isinstance(level, Mapping):
            continue
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and 0 < price < 1 and size > 0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda row: row["price"])


def cost_for_shares(bucket: Mapping[str, Any], shares: float, fee_rate: float) -> dict[str, Any] | None:
    remaining, principal, fee = shares, 0.0, 0.0
    used = []
    for level in ask_levels(bucket):
        quantity = min(remaining, level["size"])
        if quantity <= 0:
            continue
        principal += quantity * level["price"]
        fee += taker_fee(quantity, level["price"], fee_rate)
        used.append({"price": level["price"], "shares": quantity})
        remaining -= quantity
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None
    return {
        "shares": round(shares, 8),
        "principal_usd": round(principal, 8),
        "fee_usd": round(fee, 8),
        "total_cost_usd": round(principal + fee, 8),
        "levels": used,
    }


def maximum_equal_shares(
    buckets: list[dict[str, Any]], budget: float, fee_rate: float,
) -> tuple[float, list[dict[str, Any]]]:
    available = [sum(level["size"] for level in ask_levels(bucket)) for bucket in buckets]
    if not available or min(available) <= 0:
        return 0.0, []
    low, high = 0.0, min(available)
    best: list[dict[str, Any]] = []
    for _ in range(60):
        middle = (low + high) / 2.0
        fills = [cost_for_shares(bucket, middle, fee_rate) for bucket in buckets]
        if all(fills) and sum(float(fill["total_cost_usd"]) for fill in fills if fill) <= budget:
            low, best = middle, [dict(fill) for fill in fills if fill]
        else:
            high = middle
    return low, best


def common_reasons(snapshot: Mapping[str, Any], contract: Mapping[str, Any]) -> list[str]:
    reasons = []
    captured = utc(snapshot.get("captured_at_utc"))
    frozen = utc(contract.get("frozen_at_utc"))
    if captured is None:
        reasons.append("CAPTURE_TIME_INVALID")
    elif frozen is not None and captured < frozen:
        reasons.append("PRE_FREEZE_BASELINE")
    if snapshot.get("settlement_identity_status") != "PROVEN":
        reasons.append("SETTLEMENT_IDENTITY_UNPROVEN")
    if snapshot.get("calibration_status") != contract.get("minimum_calibration_status"):
        reasons.append("CALIBRATION_UNPROVEN")
    if int(number(snapshot.get("independent_model_families")) or 0) < int(contract["minimum_independent_model_families"]):
        reasons.append("MODEL_FAMILIES_INSUFFICIENT")
    return reasons


def eligible_yes_buckets(snapshot: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    captured = utc(snapshot.get("captured_at_utc"))
    reasons = common_reasons(snapshot, contract)
    result = []
    for bucket in snapshot.get("buckets") or []:
        if not isinstance(bucket, dict) or str(bucket.get("side") or "").upper() != "YES":
            continue
        probability = number(bucket.get("model_probability"))
        interval = bucket.get("interval") if isinstance(bucket.get("interval"), dict) else {}
        quote = bucket.get("quote") if isinstance(bucket.get("quote"), dict) else {}
        quote_at = utc(quote.get("captured_at_utc"))
        if not bucket.get("token_id") or probability is None or not 0 <= probability <= 1:
            continue
        if number(interval.get("low")) is None or number(interval.get("high")) is None:
            continue
        if captured is None or quote_at is None or abs((quote_at - captured).total_seconds()) > float(contract["maximum_quote_age_seconds"]):
            continue
        if not quote.get("book_hash") or not ask_levels(bucket):
            continue
        result.append(dict(bucket))
    if not result:
        reasons.append("NO_COMPLETE_YES_BUCKETS")
    return sorted(result, key=lambda row: float(number((row.get("interval") or {}).get("low")) or 0)), reasons


def exact_decision(snapshot: Mapping[str, Any], buckets: list[dict[str, Any]], contract: Mapping[str, Any]) -> dict[str, Any]:
    selected = max(buckets, key=lambda row: (float(number(row.get("model_probability")) or 0), str(row.get("token_id"))))
    shares, fills = maximum_equal_shares([selected], float(contract["paper_budget_usd_including_fee"]), float(contract["fee_rate"]))
    minimum = number((selected.get("quote") or {}).get("order_min_size")) or 5.0
    probability = float(selected["model_probability"])
    cost = sum(float(fill["total_cost_usd"]) for fill in fills)
    all_in = cost / shares if shares > 0 else None
    reasons = []
    if not fills or shares < minimum:
        reasons.append("EXECUTABLE_MINIMUM_OR_DEPTH_FAILED")
    if all_in is None or all_in > probability - float(contract["exact_yes_minimum_edge"]):
        reasons.append("EXACT_EDGE_BELOW_FLOOR")
    return decision_record("exact_yes", snapshot, [selected], shares, fills, probability, all_in, reasons)


def safe_basket_decision(snapshot: Mapping[str, Any], buckets: list[dict[str, Any]], contract: Mapping[str, Any]) -> dict[str, Any]:
    center_index = max(range(len(buckets)), key=lambda index: (float(number(buckets[index].get("model_probability")) or 0), str(buckets[index].get("token_id"))))
    selected = buckets[center_index - 1:center_index + 2] if 0 < center_index < len(buckets) - 1 else []
    reasons = []
    if len(selected) != 3:
        reasons.append("THREE_ADJACENT_BUCKETS_UNAVAILABLE")
        return decision_record("safe_basket", snapshot, selected, 0, [], sum(float(number(row.get("model_probability")) or 0) for row in selected), None, reasons)
    for left, right in zip(selected, selected[1:]):
        if abs(float((left.get("interval") or {})["high"]) - float((right.get("interval") or {})["low"])) > 1e-7:
            reasons.append("BASKET_INTERVALS_NOT_ADJACENT")
    shares, fills = maximum_equal_shares(selected, float(contract["paper_budget_usd_including_fee"]), float(contract["fee_rate"]))
    minimum = max(number((row.get("quote") or {}).get("order_min_size")) or 5.0 for row in selected)
    probability = sum(float(row["model_probability"]) for row in selected)
    cost = sum(float(fill["total_cost_usd"]) for fill in fills)
    all_in = cost / shares if shares > 0 else None
    if not fills or shares < minimum:
        reasons.append("EXECUTABLE_MINIMUM_OR_DEPTH_FAILED")
    if all_in is None or all_in > probability - float(contract["safe_basket_minimum_edge"]):
        reasons.append("BASKET_EDGE_BELOW_FLOOR")
    if all_in is None or all_in > float(contract["safe_basket_maximum_all_in_price"]):
        reasons.append("BASKET_PRICE_ABOVE_CAP")
    return decision_record("safe_basket", snapshot, selected, shares, fills, probability, all_in, reasons)


def decision_record(
    strategy: str, snapshot: Mapping[str, Any], buckets: list[dict[str, Any]],
    shares: float, fills: list[dict[str, Any]], probability: float,
    all_in: float | None, reasons: list[str],
) -> dict[str, Any]:
    settlement = snapshot.get("official_settlement") if isinstance(snapshot.get("official_settlement"), dict) else {}
    tokens = [str(row.get("token_id")) for row in buckets]
    total_cost = sum(float(row.get("total_cost_usd") or 0) for row in fills)
    status = "REJECTED" if reasons else "PAPER_ENTRY"
    pnl = None
    won = None
    if status == "PAPER_ENTRY" and settlement.get("status") == "SETTLED" and settlement.get("winning_token_id"):
        won = str(settlement.get("winning_token_id")) in tokens
        pnl = round((shares if won else 0.0) - total_cost, 8)
        status = "SETTLED_WIN" if won else "SETTLED_LOSS"
    return {
        "strategy": strategy,
        "status": status,
        "station": snapshot.get("station"),
        "city": snapshot.get("city"),
        "local_date": snapshot.get("local_date"),
        "snapshot_id": snapshot.get("snapshot_id"),
        "captured_at_utc": snapshot.get("captured_at_utc"),
        "token_ids": tokens,
        "model_probability": round(probability, 8),
        "equal_shares": round(shares, 8),
        "fills": fills,
        "total_cost_usd": round(total_cost, 8),
        "all_in_price_per_winning_share": round(all_in, 8) if all_in is not None else None,
        "edge": round(probability - all_in, 8) if all_in is not None else None,
        "rejection_reasons": sorted(set(reasons)),
        "official_winner_in_position": won,
        "settlement_pnl_usd": pnl,
    }


def metrics(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    material = list(rows)
    entries = [row for row in material if row.get("status") in {"PAPER_ENTRY", "SETTLED_WIN", "SETTLED_LOSS"}]
    closed = [row for row in entries if row.get("settlement_pnl_usd") is not None]
    pnls = sorted((float(row["settlement_pnl_usd"]) for row in closed), reverse=True)
    city_profit: dict[str, float] = defaultdict(float)
    for row in closed:
        city_profit[str(row.get("station") or "")] += float(row["settlement_pnl_usd"])
    total = sum(pnls)
    positive_city_profit = sum(value for value in city_profit.values() if value > 0)
    largest_share = max(city_profit.values(), default=0) / positive_city_profit if positive_city_profit > 0 else None
    return {
        "attempts": len(material),
        "entries": len(entries),
        "closed": len(closed),
        "wins": sum(row.get("status") == "SETTLED_WIN" for row in closed),
        "losses": sum(row.get("status") == "SETTLED_LOSS" for row in closed),
        "invested_usd": round(sum(float(row.get("total_cost_usd") or 0) for row in entries), 8),
        "net_pnl_usd": round(total, 8),
        "pnl_without_top3_usd": round(sum(pnls[3:]), 8),
        "largest_city_positive_profit_share": round(largest_share, 8) if largest_share is not None else None,
        "rejection_reasons": dict(Counter(reason for row in material for reason in row.get("rejection_reasons") or [])),
    }


def build_report(snapshots: Iterable[Mapping[str, Any]], contract: Mapping[str, Any]) -> dict[str, Any]:
    validate_contract(contract)
    selected: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    rejected_windows = Counter()
    baseline = 0
    for snapshot in sorted(snapshots, key=lambda row: str(row.get("captured_at_utc") or "")):
        captured = utc(snapshot.get("captured_at_utc"))
        if captured is None:
            rejected_windows["CAPTURE_TIME_INVALID"] += 1
            continue
        if captured < utc(contract["frozen_at_utc"]):
            baseline += 1
            continue
        window = window_for(
            captured, str(snapshot.get("local_date") or ""),
            str(snapshot.get("station_timezone") or ""), contract["windows"],
        )
        if window is None:
            rejected_windows["OUTSIDE_FROZEN_WINDOWS"] += 1
            continue
        key = (str(snapshot.get("station") or ""), str(snapshot.get("local_date") or ""), window)
        if key in selected:
            continue
        _buckets, reasons = eligible_yes_buckets(snapshot, contract)
        if reasons:
            rejected_windows.update(reasons)
            continue
        selected[key] = snapshot

    decisions = []
    for (_, _, window), snapshot in selected.items():
        buckets, reasons = eligible_yes_buckets(snapshot, contract)
        if reasons:
            for strategy in contract["strategies"]:
                decisions.append(decision_record(strategy, snapshot, [], 0, [], 0, None, reasons))
            continue
        exact = exact_decision(snapshot, buckets, contract)
        basket = safe_basket_decision(snapshot, buckets, contract)
        exact["window"] = basket["window"] = window
        decisions.extend((exact, basket))

    cohorts = {}
    for window in contract["windows"]:
        for strategy in contract["strategies"]:
            name = f"{window}_{strategy}"
            cohorts[name] = metrics(row for row in decisions if row.get("window") == window and row.get("strategy") == strategy)
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "LOCAL_READY_WAITING_FOR_POST_FREEZE_INPUT" if not selected else "LOCAL_FORWARD_EVIDENCE",
        "baseline_snapshots_excluded": baseline,
        "selected_station_day_windows": len(selected),
        "window_rejections": dict(rejected_windows),
        "cohorts": cohorts,
        "decisions": decisions,
        "interpretation": "Early/late and Exact/Basket cohorts overlap and must never be added together.",
        "safety": contract["safety"],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", type=Path, default=ROOT / "config/polymeteo_exact_local_v1.json")
    parser.add_argument("--snapshots", type=Path)
    parser.add_argument("--weatherbuck", type=Path, default=ROOT / "outputs/weatherbuck_market_first_state.json")
    parser.add_argument("--calibration-manifest", type=Path, default=ROOT / "config/station_model_calibration_v2/manifest.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/polymeteo_exact_local_v1/latest.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    contract = read_json(args.contract)
    registry = station_registry(read_json(args.calibration_manifest))
    if args.snapshots:
        source = read_json(args.snapshots)
        snapshots = source.get("snapshots") if isinstance(source.get("snapshots"), list) else []
    else:
        snapshots = adapt_weatherbuck_cases(read_json(args.weatherbuck), registry)
    report = build_report(snapshots, contract)
    atomic_json(args.output, report)
    print(json.dumps({key: report[key] for key in ("status", "baseline_snapshots_excluded", "selected_station_day_windows", "cohorts")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
