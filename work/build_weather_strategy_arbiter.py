#!/usr/bin/env python3
"""Unify screenshot-derived weather strategies in shadow/paper mode.

The arbiter reads captured ladder books only. It never sends Telegram messages,
places orders, or changes live/risk controls. One highest-priority mode may be
active per station so contradictory ideas cannot coexist silently.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict, deque
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from temperature_units import dimensional_integrity_reason


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUTPUTS = ROOT / "outputs"
BOOK_DIR = OUTPUTS / "temperature_ladder_books"
TAIL_BYTES = 64 * 1024 * 1024
FACT_MAX_AGE_MIN = 45.0
WU_MAX_AGE_MIN = 15.0
NEAR_MODEL_EDGE_C = 0.15
TP_RETURN = 0.25
WEATHER_TAKER_FEE_RATE = 0.05
MAX_PAIR_LEG_SKEW_SECONDS = 120
OBSERVATION_ONLY_PERMISSION = "SHADOW_OBSERVATION_ONLY"
ECONOMIC_ENTRY_DISABLED_REASON = (
    "weather_strategy_arbiter_new_economic_entries_disabled_single_owner_v1"
)

PRIORITY = {
    "SOURCE_SETTLEMENT_OVERRIDE": 400,
    "FACT_CONFIRMED_PAIR": 325,
    "ADJACENT_EXCLUSION_PAIR": 320,
    "PEAK_LOCKED_FAVORITE_RECOVERY": 300,
    "NEXT_DEGREE_RECOVERY": 200,
}
INVALID_HERBIE_STATUSES = {
    "", "missing", "stale", "low_quality", "unusable_observation",
    "market_date_not_current_local_day", "market_date_mismatch", "unavailable",
}


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl(paths: Iterable[Path], max_bytes: int | None = None) -> Iterable[dict[str, Any]]:
    for path in paths:
        if not path.exists():
            continue
        with path.open("rb") as handle:
            if max_bytes and path.stat().st_size > max_bytes:
                handle.seek(path.stat().st_size - max_bytes)
                handle.readline()
            for raw in handle:
                try:
                    row = json.loads(raw)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(row, dict):
                    yield row


def atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def bucket(row: dict[str, Any]) -> float | None:
    label = str(row.get("bucket_label") or "").strip()
    if label.startswith(("<", ">", "<=", ">=", "≤", "≥")):
        return None
    return fnum(row.get("bucket_c_normalized"))


def levels(value: Any, reverse: bool = False) -> list[dict[str, float]]:
    result = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        price, size = fnum(item.get("price")), fnum(item.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            result.append({"price": price, "size": size})
    return sorted(result, key=lambda item: item["price"], reverse=reverse)


def buy_fill(row: dict[str, Any], dollars: float) -> dict[str, Any]:
    remaining, shares, cost = dollars, 0.0, 0.0
    for level in levels(row.get("asks_top")):
        used = min(remaining, level["price"] * level["size"])
        shares += used / level["price"]
        cost += used
        remaining -= used
        if remaining <= 1e-9:
            break
    return {
        "fully_filled": remaining <= 1e-9,
        "stake_usd": dollars,
        "cost_usd": round(cost, 8),
        "shares": round(shares, 8),
        "avg_price": round(cost / shares, 8) if shares else None,
    }


def sell_fill(row: dict[str, Any], shares: float) -> dict[str, Any]:
    remaining, proceeds = shares, 0.0
    for level in levels(row.get("bids_top"), reverse=True):
        used = min(remaining, level["size"])
        proceeds += used * level["price"]
        remaining -= used
        if remaining <= 1e-9:
            break
    sold = shares - remaining
    return {
        "fully_filled": remaining <= 1e-9,
        "shares_sold": round(sold, 8),
        "avg_price": round(proceeds / sold, 8) if sold else None,
        "proceeds_usd": round(proceeds, 8),
    }


def taker_fee(shares: float, price: float) -> float:
    return shares * WEATHER_TAKER_FEE_RATE * price * (1.0 - price)


def passport_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(row.get("station")): row
        for row in payload.get("rows", [])
        if isinstance(row, dict) and row.get("station")
    }


def provider_for(station: str, passports: dict[str, dict[str, Any]]) -> str:
    return str(passports.get(station, {}).get("official_provider") or "")


def weather(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("weather_facts")
    return value if isinstance(value, dict) else {}


def common_source_ok(row: dict[str, Any], provider: str) -> tuple[bool, list[str]]:
    fact = weather(row)
    reasons = []
    if not fact.get("captured_with_book"):
        reasons.append("weather_not_captured_with_book")
    if not fact.get("fresh") or not fact.get("date_aligned"):
        reasons.append("weather_stale_or_wrong_date")
    age = fnum(fact.get("observation_age_minutes"))
    if age is None or not 0 <= age <= FACT_MAX_AGE_MIN:
        reasons.append("observation_older_than_45m")
    if fnum(fact.get("observed_max_c")) is None or fnum(fact.get("current_temp_c")) is None:
        reasons.append("temperature_fact_missing")
    unit_reason = dimensional_integrity_reason(
        station=row.get("icao"),
        market_unit=fact.get("market_temperature_unit") or row.get("market_unit"),
        current_c=fact.get("current_temp_c"),
        observed_c=fact.get("observed_max_c"),
        current_market=fact.get("current_temp_market_unit"),
        observed_market=fact.get("observed_max_market_unit"),
    )
    if unit_reason:
        reasons.append(f"temperature_unit_integrity:{unit_reason}")
    if "wunderground" in provider.lower():
        wu_age, delta = fnum(fact.get("wu_age_minutes")), fnum(fact.get("wu_metar_delta_c"))
        if not fact.get("wu_present") or wu_age is None or not 0 <= wu_age <= WU_MAX_AGE_MIN:
            reasons.append("official_wu_not_fresh")
        if delta is None or abs(delta) > 0.5:
            reasons.append("official_wu_metar_conflict")
    return not reasons, reasons


def model_votes(row: dict[str, Any], target: float) -> dict[str, dict[str, Any]]:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    result: dict[str, dict[str, Any]] = {}
    low, high = target - 0.5, target + 0.5
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        status = str(item.get("fusion_status") or "").lower()
        forecast = fnum(item.get("adjusted_tmax_c")) if name == "herbie" else fnum(item.get("tmax_c"))
        valid = forecast is not None and not (name == "herbie" and status in INVALID_HERBIE_STATUSES)
        if not valid:
            relation = "abstain"
        elif low <= forecast <= high:
            relation = "exact"
        elif low - NEAR_MODEL_EDGE_C <= forecast < low or high < forecast <= high + NEAR_MODEL_EDGE_C:
            relation = "near"
        elif forecast > high + NEAR_MODEL_EDGE_C:
            relation = "overshoot"
        else:
            relation = "below"
        result[name] = {"forecast_c": forecast, "status": status or None, "relation": relation, "usable": valid}
    return result


def exact_probability(row: dict[str, Any]) -> float | None:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    proxy = features.get("exact_bucket_probability") if isinstance(features.get("exact_bucket_probability"), dict) else {}
    return fnum(proxy.get("probability"))


def compact(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in (
            "captured_at_utc", "local_date", "icao", "city", "side", "bucket_label",
            "bucket_c_normalized", "token_id", "fetch_status", "best_bid", "best_ask",
            "asks_top", "bids_top", "event_url", "model_features", "weather_facts",
        )
    }


def pair_fill(yes_row: dict[str, Any], no_row: dict[str, Any], total_stake: float = 10.0) -> dict[str, Any]:
    yes_unit, no_unit = buy_fill(yes_row, 1.0), buy_fill(no_row, 1.0)
    if not yes_unit.get("fully_filled") or not no_unit.get("fully_filled"):
        return {"fully_filled": False}
    unit_cost = float(yes_unit["avg_price"]) + float(no_unit["avg_price"])
    shares = total_stake / unit_cost
    yes_fill = buy_fill(yes_row, shares * float(yes_unit["avg_price"]))
    no_fill = buy_fill(no_row, shares * float(no_unit["avg_price"]))
    fully = yes_fill.get("fully_filled") and no_fill.get("fully_filled")
    cost = float(yes_fill.get("cost_usd") or 0) + float(no_fill.get("cost_usd") or 0)
    yes_shares = float(yes_fill.get("shares") or 0)
    no_shares = float(no_fill.get("shares") or 0)
    q = min(yes_shares, no_shares)
    yes_fee = taker_fee(yes_shares, float(yes_fill.get("avg_price") or 0))
    no_fee = taker_fee(no_shares, float(no_fill.get("avg_price") or 0))
    entry_fees = yes_fee + no_fee
    total_cost = cost + entry_fees
    yes_at = parse_time(yes_row.get("captured_at_utc"))
    no_at = parse_time(no_row.get("captured_at_utc"))
    leg_skew_seconds = abs((yes_at - no_at).total_seconds()) if yes_at and no_at else None
    return {
        "fully_filled": bool(fully), "stake_usd": total_stake, "unit_cost": round(unit_cost, 8),
        "equal_shares_each": round(q, 8), "yes_next": yes_fill, "no_current": no_fill,
        "entry_fees_usd": round(entry_fees, 8), "total_cost_usd": round(total_cost, 8),
        "yes_captured_at_utc": yes_row.get("captured_at_utc"),
        "no_captured_at_utc": no_row.get("captured_at_utc"),
        "leg_skew_seconds": leg_skew_seconds,
        "scenario_pnl_usd": {
            "current_bucket_wins": round(-total_cost, 8),
            "next_bucket_wins": round(yes_shares + no_shares - total_cost, 8),
            "other_bucket_wins": round(no_shares - total_cost, 8),
        },
    }


def pair_entry_synchronized(pair: dict[str, Any]) -> bool:
    skew = fnum(pair.get("leg_skew_seconds"))
    return skew is not None and 0 <= skew <= MAX_PAIR_LEG_SKEW_SECONDS


def source_override_candidate(
    station: str,
    ladder: dict[tuple[str, float], dict[str, Any]],
    passports: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    passport = passports.get(station, {})
    if "wunderground" not in str(passport.get("official_provider") or "").lower():
        return None
    official = fnum(passport.get("source_lag_official_max_c"))
    original = fnum(passport.get("source_lag_original_observed_max_c"))
    candidate = ladder.get(("YES", official)) if official is not None else None
    if candidate is None or original is None or abs(official - original) < 0.75:
        return None
    fact = weather(candidate)
    wu_age, delta = fnum(fact.get("wu_age_minutes")), fnum(fact.get("wu_metar_delta_c"))
    observed = fnum(fact.get("observed_max_c"))
    if not fact.get("wu_present") or wu_age is None or wu_age > WU_MAX_AGE_MIN or delta is None or abs(delta) < 0.75:
        return None
    if observed is None or abs(observed - original) > 0.5:
        return None
    fill = buy_fill(candidate, 10.0)
    if not fill.get("fully_filled"):
        return None
    evidence_at = parse_time(passport.get("generated_at_utc"))
    captured_at = parse_time(candidate.get("captured_at_utc"))
    explicitly_closed = (
        str(passport.get("audit_status") or "").lower() == "closed"
        or str(passport.get("market_price_status") or "").lower() == "blocked"
        or str(passport.get("permission") or "").lower() in {"manual_replay_only", "watch_only"}
    )
    causal_at_open = bool(evidence_at and captured_at and evidence_at <= captured_at and not explicitly_closed)
    return {
        "mode": "SOURCE_SETTLEMENT_OVERRIDE", "priority": PRIORITY["SOURCE_SETTLEMENT_OVERRIDE"],
        "candidate": candidate, "target_bucket_c": official, "entry_fill_10usd": fill,
        "source": {"official_provider": passport.get("official_provider"), "official_max_c": official,
                   "live_proxy_max_c": original, "wu_age_minutes": wu_age, "wu_metar_delta_c": delta},
        "shadow_blocks": [f"BUY NO {official:g}", f"BUY YES {original:g}"],
        "evidence_available_at_utc": passport.get("generated_at_utc"),
        "causal_at_open": causal_at_open,
        "shadow_permission": "SHADOW_PAPER_ONLY" if causal_at_open else "SHADOW_REPLAY_ONLY",
        "reason": "official settlement source disagrees with the live METAR proxy",
    }


def detect_candidates(
    station: str,
    ladder: dict[tuple[str, float], dict[str, Any]],
    history: dict[tuple[str, str], deque[tuple[datetime, float]]],
    passports: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    override = source_override_candidate(station, ladder, passports)
    if override:
        candidates.append(override)

    yes_rows = {b: row for (side, b), row in ladder.items() if side == "YES"}
    if not yes_rows:
        return candidates
    fact_row = max(yes_rows.values(), key=lambda row: str(row.get("captured_at_utc")))
    fact = weather(fact_row)
    observed, current = fnum(fact.get("observed_max_c")), fnum(fact.get("current_temp_c"))
    if observed is None or current is None or abs(observed - round(observed)) > 0.26:
        return candidates
    base = float(round(observed))
    provider = provider_for(station, passports)
    source_ok, source_reasons = common_source_ok(fact_row, provider)
    if not source_ok:
        return candidates

    current_yes, next_yes, current_no = yes_rows.get(base), yes_rows.get(base + 1), ladder.get(("NO", base))
    exact_reached_lock = False
    if current_yes:
        current_votes = model_votes(current_yes, base)
        current_support = sum(item["relation"] in {"exact", "near"} for item in current_votes.values())
        current_overshoot = sum(item["relation"] == "overshoot" for item in current_votes.values())
        remaining = fnum(fact.get("remaining_gain_c"))
        trajectory_locked = (
            remaining is not None and remaining <= 0.2
            and str(fact.get("trading_bias") or "") == "wait"
        )
        exact_reached_lock = (
            str(fact.get("temperature_phase") or "") == "past_peak"
            and remaining is not None and remaining <= 1.0
            and (trajectory_locked or (current_support >= 2 and current_overshoot <= 1))
        )
    if current_yes and next_yes:
        votes = model_votes(next_yes, base + 1)
        useful = [item for item in votes.values() if item["relation"] in {"exact", "near", "overshoot"}]
        exact = [item for item in votes.values() if item["relation"] == "exact"]
        next_fill = buy_fill(next_yes, 10.0)
        leader_bid = fnum(current_yes.get("best_bid")) or 0.0
        phase = str(fact.get("temperature_phase") or "")
        next_degree_fact_ok = current >= base - 0.25 or (
            phase in {"morning_build", "afternoon_build", "near_peak"} and not fact.get("closeout_mode")
        )
        if (
            not exact_reached_lock
            and not fact.get("closeout_mode") and next_degree_fact_ok
            and leader_bid >= 0.55 and len(useful) >= 2 and exact
            and next_fill.get("fully_filled") and (fnum(next_fill.get("avg_price")) or 2) <= 0.25
        ):
            warnings = []
            if (fnum(fact.get("remaining_gain_c")) or 0) < 0.2:
                warnings.append("remaining_gain_model_disagrees")
            if fact.get("temperature_phase") == "past_peak":
                warnings.append("past_peak_requires_model_override")
            candidates.append({
                "mode": "NEXT_DEGREE_RECOVERY", "priority": PRIORITY["NEXT_DEGREE_RECOVERY"],
                "candidate": next_yes, "target_bucket_c": base + 1, "entry_fill_10usd": next_fill,
                "leader_bucket_c": base, "leader_bid": leader_bid, "model_votes": votes,
                "warnings": warnings, "source_reasons": source_reasons,
                "weather_facts": fact,
                "reason": "next degree is model-supported while the current leader is still expensive",
            })

        if current_no:
            pair = pair_fill(next_yes, current_no, 10.0)
            remaining = fnum(fact.get("remaining_gain_c"))
            herbie_relation = votes["herbie"]["relation"]
            fact_pair_eligible = (
                not fact.get("closeout_mode")
                and current >= base - 0.25
                and phase in {"morning_build", "afternoon_build", "near_peak"}
                and remaining is not None and remaining >= 0.2
                and 0.55 <= leader_bid <= 0.95
                and herbie_relation in {"exact", "near", "overshoot"}
                and pair.get("fully_filled")
                and pair_entry_synchronized(pair)
                and 0.10 <= (fnum(pair.get("unit_cost")) or 2) <= 0.60
            )
            if fact_pair_eligible:
                candidates.append({
                    "mode": "FACT_CONFIRMED_PAIR", "priority": PRIORITY["FACT_CONFIRMED_PAIR"],
                    "candidate": next_yes, "pair_no": current_no, "target_bucket_c": base + 1,
                    "excluded_bucket_c": base, "entry_pair_10usd": pair, "leader_bid": leader_bid,
                    "model_votes": votes, "source_reasons": source_reasons,
                    "weather_facts": fact, "cohort_rule_version": "fact_confirmed_pair_v1",
                    "reason": "fresh integer fact plus remaining heat and Herbie support the next degree",
                })
            if (
                not exact_reached_lock
                and not fact.get("closeout_mode") and current >= base - 0.25
                and leader_bid >= 0.55 and len(useful) >= 2 and exact
                and pair.get("fully_filled") and pair_entry_synchronized(pair)
                and (fnum(pair.get("unit_cost")) or 2) <= 0.60
            ):
                candidates.append({
                    "mode": "ADJACENT_EXCLUSION_PAIR", "priority": PRIORITY["ADJACENT_EXCLUSION_PAIR"],
                    "candidate": next_yes, "pair_no": current_no, "target_bucket_c": base + 1,
                    "excluded_bucket_c": base, "entry_pair_10usd": pair, "leader_bid": leader_bid,
                    "model_votes": votes, "source_reasons": source_reasons,
                    "weather_facts": fact,
                    "reason": "NO current plus YES next profits unless the current bucket remains final",
                })

    if current_yes:
        next_row = yes_rows.get(base + 1)
        points = history.get((station, str(next_row.get("token_id")))) if next_row else None
        upper_peak = max((bid for _, bid in points), default=0.0) if points else 0.0
        upper_bid = fnum(next_row.get("best_bid")) if next_row else None
        current_fill = buy_fill(current_yes, 10.0)
        probability = exact_probability(current_yes)
        votes = model_votes(current_yes, base)
        model_support = sum(item["relation"] in {"exact", "near"} for item in votes.values())
        model_overshoot = sum(item["relation"] == "overshoot" for item in votes.values())
        remaining = fnum(fact.get("remaining_gain_c"))
        phase_locked = (
            fact.get("temperature_phase") == "past_peak"
            and (bool(fact.get("closeout_mode")) or str(fact.get("day_state")) == "PEAK_LOCKED")
            and remaining is not None and remaining <= 1.0
        )
        price = fnum(current_fill.get("avg_price"))
        value_ok = probability is not None and price is not None and probability >= price + 0.03
        if (
            phase_locked and current <= base and max(upper_peak, upper_bid or 0) >= 0.25
            and current_fill.get("fully_filled") and (price or 2) <= 0.35
            and model_overshoot >= 2 and (value_ok or model_support >= 1)
        ):
            candidates.append({
                "mode": "PEAK_LOCKED_FAVORITE_RECOVERY", "priority": PRIORITY["PEAK_LOCKED_FAVORITE_RECOVERY"],
                "candidate": current_yes, "target_bucket_c": base, "entry_fill_10usd": current_fill,
                "false_upper_bucket_c": base + 1, "false_upper_recent_peak_bid": round(upper_peak, 6),
                "false_upper_latest_bid": upper_bid, "exact_probability": probability, "model_votes": votes,
                "source_reasons": source_reasons,
                "weather_facts": fact,
                "shadow_blocks": [f"BUY YES {base + 1:g}"],
                "reason": "observed maximum is locked while the market abandons an overheated upper neighbor",
            })
    return candidates


def build(
    rows: Iterable[dict[str, Any]],
    date: str,
    passports: dict[str, dict[str, Any]] | None = None,
    seed_signals: Iterable[dict[str, Any]] = (),
    presorted: bool = False,
    independent_audit: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    def valid_rows() -> Iterable[dict[str, Any]]:
        for row in rows:
            if (
                str(row.get("local_date")) == date and str(row.get("side")).upper() in {"YES", "NO"}
                and row.get("fetch_status") == "ok" and row.get("token_id") and row.get("captured_at_utc")
                and bucket(row) is not None
            ):
                yield compact(row)

    source: Iterable[dict[str, Any]]
    if presorted:
        def ordered_time_buckets() -> Iterable[dict[str, Any]]:
            time_key = (
                (lambda row: str(row.get("captured_at_utc")))
                if independent_audit
                else (lambda row: str(row.get("captured_at_utc"))[:16])
            )
            for _, time_rows in groupby(valid_rows(), key=time_key):
                batch = list(time_rows)
                batch.sort(key=lambda row: (str(row.get("icao")), str(row.get("side")), bucket(row) or -999))
                yield from batch

        source = ordered_time_buckets()
    else:
        materialized = list(valid_rows())
        materialized.sort(key=lambda row: (
            str(row.get("captured_at_utc")) if independent_audit else str(row.get("captured_at_utc"))[:16],
            str(row.get("icao")), str(row.get("side")), bucket(row) or -999,
        ))
        source = materialized
    passports = passports or {}
    latest: dict[tuple[str, str, float], dict[str, Any]] = {}
    latest_by_token: dict[str, dict[str, Any]] = {}
    history: dict[tuple[str, str], deque[tuple[datetime, float]]] = defaultdict(deque)
    signals: dict[str, dict[str, Any]] = {
        str(row.get("signal_key")): dict(row) for row in seed_signals
        if row.get("signal_key") and str(row.get("date")) == date
    }
    def control_key(station: str, mode: Any) -> str:
        return f"{mode}|{station}" if independent_audit else station

    active: dict[str, str] = {
        control_key(str(row.get("station")), row.get("mode")): key
        for key, row in signals.items() if row.get("active")
    }
    station_locked: dict[str, str] = {
        control_key(str(row.get("station")), row.get("mode")): key for key, row in signals.items()
        if row.get("status") == "paper_tp_closed"
    }

    def mark(signal: dict[str, Any], at: str) -> None:
        opened_at, evaluated_at = parse_time(signal.get("opened_at_utc")), parse_time(at)
        if opened_at and evaluated_at and evaluated_at < opened_at:
            return
        station = str(signal.get("station"))
        exit_proof: dict[str, Any] | None = None
        if signal.get("mode") in {"ADJACENT_EXCLUSION_PAIR", "FACT_CONFIRMED_PAIR"}:
            legs = signal.get("legs") if isinstance(signal.get("legs"), list) else []
            proceeds, exit_fees, fully = 0.0, 0.0, True
            exit_rows = []
            exit_legs = []
            for leg in legs:
                row = latest_by_token.get(str(leg.get("token_id") or ""))
                if row:
                    exit_rows.append(row)
                exit_fill = sell_fill(row, float(leg.get("shares") or 0)) if row else {"fully_filled": False}
                fully = fully and bool(exit_fill.get("fully_filled"))
                proceeds += float(exit_fill.get("proceeds_usd") or 0)
                if exit_fill.get("fully_filled") and exit_fill.get("avg_price") is not None:
                    leg_fee = taker_fee(float(exit_fill.get("shares_sold") or 0), float(exit_fill["avg_price"]))
                    exit_fees += leg_fee
                    exit_legs.append({
                        "token_id": str(leg.get("token_id") or ""),
                        "captured_at_utc": row.get("captured_at_utc") if row else None,
                        "shares_requested": float(leg.get("shares") or 0),
                        **exit_fill,
                        "exit_fee_usd": round(leg_fee, 8),
                    })
            exit_times = [parse_time(row.get("captured_at_utc")) for row in exit_rows]
            if (
                len(exit_times) != len(legs) or not all(exit_times)
                or (max(exit_times) - min(exit_times)).total_seconds() > MAX_PAIR_LEG_SKEW_SECONDS
            ):
                fully = False
            if fully:
                pnl = proceeds - exit_fees - float(signal.get("entry_cost_usd") or 10)
                signal["latest_exit_fees_usd"] = round(exit_fees, 8)
                signal["latest_executable_pnl_usd"] = round(pnl, 8)
                signal["max_executable_pnl_usd"] = max(fnum(signal.get("max_executable_pnl_usd")) or pnl, pnl)
                exit_proof = {
                    "schema_version": 1,
                    "captured_at_utc": at,
                    "fully_filled": True,
                    "legs": exit_legs,
                    "proceeds_usd": round(proceeds, 8),
                    "exit_fees_usd": round(exit_fees, 8),
                    "realized_pnl_usd": round(pnl, 8),
                }
        else:
            row = latest_by_token.get(str(signal.get("token_id") or ""))
            shares = fnum(signal.get("entry_shares"))
            if row and shares:
                exit_fill = sell_fill(row, shares)
                signal["latest_bid"] = fnum(row.get("best_bid"))
                if exit_fill.get("fully_filled") and exit_fill.get("avg_price") is not None:
                    exit_fee = taker_fee(float(exit_fill.get("shares_sold") or 0), float(exit_fill["avg_price"]))
                    pnl = float(exit_fill["proceeds_usd"]) - exit_fee - float(signal.get("entry_cost_usd") or 10)
                    signal["latest_exit_fees_usd"] = round(exit_fee, 8)
                    signal["latest_executable_pnl_usd"] = round(pnl, 8)
                    signal["max_executable_pnl_usd"] = max(fnum(signal.get("max_executable_pnl_usd")) or pnl, pnl)
                    exit_proof = {
                        "schema_version": 1,
                        "captured_at_utc": at,
                        "fully_filled": True,
                        "token_id": str(signal.get("token_id") or ""),
                        "book_captured_at_utc": row.get("captured_at_utc"),
                        "shares_requested": shares,
                        **exit_fill,
                        "exit_fees_usd": round(exit_fee, 8),
                        "realized_pnl_usd": round(pnl, 8),
                    }
        signal["tp_25_hit"] = (fnum(signal.get("max_executable_pnl_usd")) or -999) >= float(signal.get("entry_cost_usd") or 10) * TP_RETURN
        current_pnl = fnum(signal.get("latest_executable_pnl_usd"))
        if (
            signal.get("active") and signal.get("shadow_permission") == "SHADOW_PAPER_ONLY"
            and current_pnl is not None and current_pnl >= float(signal.get("entry_cost_usd") or 10) * TP_RETURN
        ):
            signal["tp_25_first_hit_at_utc"] = signal.get("tp_25_first_hit_at_utc") or at
            signal["paper_realized_pnl_usd"] = current_pnl
            signal["paper_exit_proof"] = exit_proof
            signal["active"] = False
            signal["status"] = "paper_tp_closed"
            lock_key = control_key(station, signal.get("mode"))
            station_locked[lock_key] = str(signal.get("signal_key"))
            if active.get(lock_key) == signal.get("signal_key"):
                active.pop(lock_key, None)
        signal["last_evaluated_at_utc"] = at

    input_rows = 0
    group_key = lambda row: (
        str(row.get("captured_at_utc")) if independent_audit else str(row.get("captured_at_utc"))[:16],
        str(row.get("icao")),
    )
    for (_, station), batch_iter in groupby(source, key=group_key):
        batch = list(batch_iter)
        input_rows += len(batch)
        at = max(str(row.get("captured_at_utc")) for row in batch)
        current_time = parse_time(at)
        for row in batch:
            side, b, token = str(row.get("side")).upper(), bucket(row), str(row.get("token_id"))
            if b is None:
                continue
            latest[(station, side, b)] = row
            latest_by_token[token] = row
            bid = fnum(row.get("best_bid"))
            if bid is not None and current_time:
                points = history[(station, token)]
                points.append((current_time, bid))
                while points and (current_time - points[0][0]).total_seconds() > 20 * 60:
                    points.popleft()
        station_ladder = {(side, b): row for (icao, side, b), row in latest.items() if icao == station}
        for signal in signals.values():
            if signal.get("station") == station:
                mark(signal, at)
        found = detect_candidates(station, station_ladder, history, passports)
        if not found:
            continue
        choices = found if independent_audit else [max(found, key=lambda item: int(item["priority"]))]
        for raw_choice in choices:
            choice = dict(raw_choice)
            target = float(choice["target_bucket_c"])
            requested_permission = str(
                choice.get("shadow_permission") or "SHADOW_PAPER_ONLY"
            )
            permission = (
                OBSERVATION_ONLY_PERMISSION
                if requested_permission == "SHADOW_PAPER_ONLY"
                else requested_permission
            )
            lane_key = control_key(station, choice["mode"])
            if lane_key in station_locked and choice["mode"] != "SOURCE_SETTLEMENT_OVERRIDE":
                continue
            replay_suffix = "|REPLAY" if permission == "SHADOW_REPLAY_ONLY" else ""
            key = f"{station}|{date}|{choice['mode']}|{target:g}{replay_suffix}"
            if key in signals:
                continue
            prior_key = active.get(lane_key)
            prior = signals.get(prior_key) if prior_key else None
            if prior and int(prior.get("priority") or 0) > int(choice["priority"]):
                continue
            if (
                prior and prior.get("tp_25_hit") and choice["mode"] != "SOURCE_SETTLEMENT_OVERRIDE"
                and target < float(prior.get("target_bucket_c") or target)
            ):
                continue
            if prior and prior_key != key and permission == "SHADOW_PAPER_ONLY":
                prior["active"] = False
                prior["status"] = "superseded"
                prior["superseded_at_utc"] = at
                prior["superseded_by"] = key
            candidate = choice.pop("candidate")
            pair_no = choice.pop("pair_no", None)
            fill = choice.get("entry_fill_10usd") or choice.get("entry_pair_10usd") or {}
            signal = {
                "schema_version": "weather_strategy_arbiter_signal_v1", "signal_key": key,
                "opened_at_utc": at, "station": station, "city": candidate.get("city"), "date": date,
                "side": "PAIR" if pair_no else "YES", "target_bucket_c": target,
                "token_id": candidate.get("token_id"), "event_url": candidate.get("event_url"),
                **choice, "entry_cost_usd": float(fill.get("total_cost_usd") or fill.get("stake_usd") or 10),
                "entry_avg_price": fnum(fill.get("avg_price")), "entry_shares": fnum(fill.get("shares")),
                "active": permission == "SHADOW_PAPER_ONLY",
                "status": (
                    "active" if permission == "SHADOW_PAPER_ONLY"
                    else "observation_only"
                    if permission == OBSERVATION_ONLY_PERMISSION
                    else "replay_only"
                ),
                "shadow_permission": permission,
                "requested_shadow_permission": requested_permission,
                "economic_entry_disabled_reason": (
                    ECONOMIC_ENTRY_DISABLED_REASON
                    if permission == OBSERVATION_ONLY_PERMISSION else None
                ),
                "paper_position_created": permission == "SHADOW_PAPER_ONLY",
                "canonical_owner": False,
                "decision_influence": False,
                "audit_lane": "independent" if independent_audit else "arbitrated",
                "safety": {"telegram_sent": False, "order_sent": False, "live_changed": False},
            }
            if pair_no:
                pair = choice["entry_pair_10usd"]
                signal["legs"] = [
                    {"side": "YES", "bucket_c": target, "token_id": candidate.get("token_id"), "shares": pair["yes_next"]["shares"]},
                    {"side": "NO", "bucket_c": float(choice["excluded_bucket_c"]), "token_id": pair_no.get("token_id"), "shares": pair["no_current"]["shares"]},
                ]
            signals[key] = signal
            if signal["active"]:
                active[lane_key] = key
            mark(signal, at)

    result = sorted(
        (enforce_signal_causality(row) for row in signals.values()),
        key=lambda row: str(row.get("opened_at_utc")),
    )
    modes = {mode: sum(row.get("mode") == mode for row in result) for mode in PRIORITY}
    causal_rows = [row for row in result if row.get("shadow_permission") == "SHADOW_PAPER_ONLY"]
    replay_rows = [row for row in result if row.get("shadow_permission") == "SHADOW_REPLAY_ONLY"]
    observation_rows = [
        row for row in result
        if row.get("shadow_permission") == OBSERVATION_ONLY_PERMISSION
    ]
    summary = {
        "schema_version": "weather_strategy_arbiter_summary_v1", "generated_at_utc": now_utc(),
        "date": date, "input_rows": input_rows, "signals": len(result),
        "active_signals": sum(bool(row.get("active")) for row in result),
        "tp_25_hits": sum(bool(row.get("tp_25_hit")) for row in result),
        "mode_counts": modes,
        "latest_executable_pnl_usd": round(sum(fnum(row.get("latest_executable_pnl_usd")) or 0 for row in result), 6),
        "max_executable_pnl_usd": round(sum(fnum(row.get("max_executable_pnl_usd")) or 0 for row in result), 6),
        "causal_signals": len(causal_rows), "replay_only_signals": len(replay_rows),
        "observation_only_signals": len(observation_rows),
        "new_economic_entries_enabled": False,
        "economic_entry_disabled_reason": ECONOMIC_ENTRY_DISABLED_REASON,
        "causal_latest_executable_pnl_usd": round(sum(fnum(row.get("latest_executable_pnl_usd")) or 0 for row in causal_rows), 6),
        "causal_paper_realized_pnl_usd": round(sum(fnum(row.get("paper_realized_pnl_usd")) or 0 for row in causal_rows), 6),
        "paper_tp_closed": sum(row.get("status") == "paper_tp_closed" for row in causal_rows),
        "audit_mode": "independent" if independent_audit else "arbitrated",
        "replay_only_latest_executable_pnl_usd": round(sum(fnum(row.get("latest_executable_pnl_usd")) or 0 for row in replay_rows), 6),
        "safety": "shadow/paper only; no Telegram and no orders",
    }
    return result, summary


def write_report(
    out: Path, date: str, rows: list[dict[str, Any]], summary: dict[str, Any],
    report_prefix: str = "weather_strategy_arbiter",
) -> None:
    payload = {"summary": summary, "rows": rows}
    atomic(out / f"{report_prefix}_{date}.json", payload)
    lines = [
        "# Weather Strategy Arbiter", "", f"- date: `{date}`", f"- signals: `{summary['signals']}`",
        f"- active: `{summary['active_signals']}`", f"- TP +25% hits: `{summary['tp_25_hits']}`",
        f"- realized paper PnL: `${summary['causal_paper_realized_pnl_usd']}`",
        f"- latest executable mark, not realized: `${summary['latest_executable_pnl_usd']}`", "",
        "| Opened UTC | City | Mode | Target | Entry | TP | Status |", "|---|---|---|---:|---:|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('opened_at_utc')} | {row.get('city')} | {row.get('mode')} | "
            f"{row.get('target_bucket_c')} | {row.get('entry_avg_price') or row.get('entry_pair_10usd', {}).get('unit_cost')} | "
            f"{row.get('tp_25_hit')} | {row.get('status')} |"
        )
    (out / f"{report_prefix}_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def latest_passport(date: str, out: Path) -> Path | None:
    exact = out / f"weather_city_passports_{date}.json"
    if exact.exists():
        return exact
    candidates = list(out.glob("weather_city_passports_*.json"))
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None


def reset_seed_for_exit_replay(row: dict[str, Any]) -> dict[str, Any]:
    """Keep the historical entry fixed while rebuilding only its later exit."""
    result = dict(row)
    result.update({"active": True, "status": "paper_open", "tp_25_hit": False})
    for key in (
        "tp_25_first_hit_at_utc", "paper_realized_pnl_usd", "paper_exit_proof",
        "latest_executable_pnl_usd", "max_executable_pnl_usd", "latest_exit_fees_usd",
    ):
        result.pop(key, None)
    return result


def sanitize_seed_signal(row: dict[str, Any]) -> dict[str, Any]:
    """Discard impossible carried exit state while preserving the original entry."""
    result = dict(row)
    opened = parse_time(result.get("opened_at_utc"))
    closed = parse_time(result.get("tp_25_first_hit_at_utc"))
    if opened and closed and closed < opened:
        result = reset_seed_for_exit_replay(result)
        result["causality_repair"] = "discarded_exit_before_entry"
    return result


def enforce_signal_causality(row: dict[str, Any]) -> dict[str, Any]:
    """Never credit an exit whose evidence predates the paper entry."""
    result = sanitize_seed_signal(row)
    opened = parse_time(result.get("opened_at_utc"))
    proof = result.get("paper_exit_proof") if isinstance(result.get("paper_exit_proof"), dict) else {}
    proof_times = [
        parse_time(proof.get("captured_at_utc")),
        parse_time(proof.get("book_captured_at_utc")),
    ]
    proof_times.extend(
        parse_time(leg.get("captured_at_utc"))
        for leg in proof.get("legs", [])
        if isinstance(leg, dict)
    )
    if opened and any(timestamp and timestamp < opened for timestamp in proof_times):
        result = reset_seed_for_exit_replay(result)
        result["causality_repair"] = "discarded_exit_evidence_before_entry"
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--book", type=Path, action="append")
    parser.add_argument("--passport", type=Path)
    parser.add_argument("--full-replay", action="store_true")
    parser.add_argument("--independent-audit", action="store_true")
    parser.add_argument("--ignore-seed", action="store_true", help="Rebuild the current report without carrying prior signal state.")
    parser.add_argument("--seed-report", type=Path, help="Keep entries from this report fixed and replay only their later exits.")
    args = parser.parse_args()
    books = args.book or [args.outputs / "temperature_ladder_books" / f"books_{args.date}.jsonl"]
    prefix = "STRATEGY_INDEPENDENT_REPLAY" if args.independent_audit else "weather_strategy_arbiter"
    report = args.outputs / f"{prefix}_{args.date}.json"
    if args.seed_report:
        seed = [
            reset_seed_for_exit_replay(row)
            for row in read_json(args.seed_report).get("rows", [])
            if isinstance(row, dict) and row.get("shadow_permission") == "SHADOW_PAPER_ONLY"
        ]
    else:
        seed = [
            sanitize_seed_signal(row)
            for row in read_json(report).get("rows", [])
            if isinstance(row, dict)
        ] if not args.full_replay and not args.ignore_seed else []
    passport_path = args.passport or latest_passport(args.date, args.outputs)
    passports = passport_map(read_json(passport_path))
    rows, summary = build(
        read_jsonl(books, None if args.full_replay or args.book else TAIL_BYTES),
        args.date, passports, seed, presorted=len(books) == 1,
        independent_audit=args.independent_audit,
    )
    write_report(args.outputs, args.date, rows, summary, prefix)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
