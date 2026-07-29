#!/usr/bin/env python3
"""Build WeatherBuck 2 learning passports from already captured paper evidence.

This report never selects an order, changes an entry, or modifies Telegram.  It
keeps the early and latest model views next to the official result so model
families can earn a future shadow weight only after enough independent closes.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


OUT = Path("/opt/weather-hunt/new-chat/outputs")
EARLY_FILENAME = "WEATHERBUCK_EARLY_VALUE.json"
WB2_FILENAME = "WEATHERBUCK_2.json"
OUTPUT_FILENAME = "WEATHERBUCK2_CITY_PASSPORTS.json"
MIN_CITY_SOURCE_CASES = 8
MIN_GLOBAL_SOURCE_CASES = 20


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".incoming")
    pending.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    pending.replace(path)


def key(row: dict[str, Any]) -> tuple[str, str, str]:
    selected = row.get("selected_leg")
    selected = selected if isinstance(selected, dict) else {}
    return (
        str(row.get("station") or "").upper(),
        str(row.get("market_date") or row.get("date") or ""),
        str(
            row.get("bucket")
            or row.get("bucket_label")
            or selected.get("bucket")
            or ""
        ),
    )


def official_bucket(case: dict[str, Any]) -> str | None:
    prices = case.get("settlement_token_prices")
    prices = prices if isinstance(prices, dict) else {}
    selected = case.get("selected_leg")
    selected = selected if isinstance(selected, dict) else {}
    token = str(selected.get("token_id") or "")
    if token and number(prices.get(token)) == 1.0:
        return str(selected.get("bucket") or "") or None
    for basket in case.get("control_baskets") or []:
        if not isinstance(basket, dict):
            continue
        token = str(basket.get("token_id") or "")
        if token and number(prices.get(token)) == 1.0:
            return str(basket.get("bucket") or "") or None
    return None


def classify_error(row: dict[str, Any], case: dict[str, Any] | None) -> list[str]:
    result: list[str] = []
    latest = row.get("early_vs_latest_model")
    latest = latest if isinstance(latest, dict) else {}
    latest_choice = str(latest.get("latest_choice_bucket") or "")
    early_choice = str(latest.get("early_choice_bucket") or "")
    truth = official_bucket(case or {})
    if truth:
        if early_choice and early_choice != truth:
            result.append("early_model_chose_other_bucket")
        if latest_choice and latest_choice != truth:
            result.append("latest_model_chose_other_bucket")
        if latest.get("leader_changed") is True:
            result.append(
                "latest_revision_helped"
                if latest_choice == truth
                else "latest_revision_did_not_help"
            )
    elif case and case.get("settlement_status") == "SETTLED":
        result.append("official_winning_bucket_not_joined")
    management = case.get("latest_fifth_layer_management") if case else {}
    management = management if isinstance(management, dict) else {}
    for scenario in management.get("observed_scenarios") or []:
        name = str(scenario.get("name") if isinstance(scenario, dict) else scenario)
        if name:
            result.append(f"weather:{name}")
    diagnostic = case.get("latest_dynamic_heating") if case else {}
    diagnostic = diagnostic if isinstance(diagnostic, dict) else {}
    for scenario in diagnostic.get("intraday_scenarios") or []:
        name = str(scenario.get("name") if isinstance(scenario, dict) else scenario)
        if name:
            result.append(f"intraday:{name}")
    return sorted(set(result)) or ["awaiting_official_result"]


def source_scorecards(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        official = row.get("official_result")
        official = official if isinstance(official, dict) else {}
        truth = number(official.get("settlement_truth_c"))
        early = row.get("early_model") if isinstance(row.get("early_model"), dict) else {}
        for detail in early.get("model_snapshot") or []:
            if not isinstance(detail, dict) or detail.get("fresh") is not True:
                continue
            value = number(detail.get("value_c"))
            family = str(detail.get("source_family") or detail.get("model") or "unknown")
            city = str(row.get("city") or "unknown")
            if value is not None and truth is not None:
                scores[("global", family)].append(abs(value - truth))
                scores[(city, family)].append(abs(value - truth))
    result: dict[str, Any] = {}
    for (scope, family), values in sorted(scores.items()):
        minimum = MIN_GLOBAL_SOURCE_CASES if scope == "global" else MIN_CITY_SOURCE_CASES
        result[f"{scope}|{family}"] = {
            "scope": scope,
            "source_family": family,
            "official_cases": len(values),
            "mean_absolute_error_c": round(sum(values) / len(values), 4),
            "weight_status": (
                "ELIGIBLE_FOR_SHADOW_WEIGHT_REVIEW"
                if len(values) >= minimum
                else "INSUFFICIENT_CASES_SHADOW_ONLY"
            ),
            "minimum_cases_for_review": minimum,
        }
    return result


def build(early: dict[str, Any], wb2: dict[str, Any]) -> dict[str, Any]:
    cases = [case for case in wb2.get("cases") or [] if isinstance(case, dict)]
    case_index = {key(case): case for case in cases}
    passports: list[dict[str, Any]] = []
    for row in early.get("rows") or []:
        if not isinstance(row, dict):
            continue
        joined = case_index.get(key(row))
        early_model = row.get("model_explanation")
        early_model = early_model if isinstance(early_model, dict) else {}
        latest = row.get("early_vs_latest_model")
        latest = latest if isinstance(latest, dict) else {}
        passports.append({
            "passport_key": "|".join(key(row)),
            "station": key(row)[0],
            "city": row.get("city"),
            "market_date": key(row)[1],
            "selected_bucket": key(row)[2],
            "early_model": {
                "snapshot_at_utc": early_model.get("snapshot_at_utc"),
                "model_values_c": early_model.get("model_values_c") or [],
                "model_center_c": early_model.get("model_center_c"),
                "model_spread_c": early_model.get("model_spread_c"),
                "model_snapshot": (row.get("model_explanation") or {}).get("model_snapshot") or [],
                "selected_probability": early_model.get("bucket_probability"),
            },
            "latest_model": {
                "snapshot_at_utc": latest.get("latest_snapshot_at_utc"),
                "choice_bucket": latest.get("latest_choice_bucket"),
                "center_shift_c": latest.get("center_shift_c"),
                "leader_changed": latest.get("leader_changed"),
                "three_baskets": latest.get("candidates") or [],
            },
            "weather_and_time": {
                "fifth_layer": (joined or {}).get("latest_fifth_layer_management") or {},
                "intraday_diagnostic": (joined or {}).get("latest_dynamic_heating") or {},
            },
            "execution": {
                "entry_ask_depth_usd": row.get("entry_ask_depth_usd"),
                "three_basket_ladder": row.get("current_plus_1_plus_2_ladder") or {},
            },
            "official_result": {
                "settlement_status": (joined or {}).get("settlement_status"),
                "settlement_truth_c": (joined or {}).get("settlement_truth_c"),
                "winning_bucket": official_bucket(joined or {}),
                "hold_pnl_after_costs_usd": (joined or {}).get("hold_settlement_pnl_usd"),
            },
            "error_labels": classify_error(row, joined),
            "paper_only": True,
            "decision_influence": False,
            "entry_filter": False,
            "live_order_allowed": False,
        })
    closed = [row for row in passports if row["official_result"].get("settlement_status") == "SETTLED"]
    return {
        "schema_version": "weatherbuck2_city_passports_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "summary": {
            "passport_rows": len(passports),
            "officially_closed_rows": len(closed),
            "source_weight_policy": (
                "No model gets a production weight here.  We only mark enough "
                "officially closed cases for a later shadow review."
            ),
            "safety": "paper-only learning report; no entry filters, Telegram, live, risk or orders",
        },
        "source_scorecards": source_scorecards(closed),
        "passports": passports,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    payload = build(
        read_json(args.outputs / EARLY_FILENAME),
        read_json(args.outputs / WB2_FILENAME),
    )
    atomic_json(args.outputs / OUTPUT_FILENAME, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
