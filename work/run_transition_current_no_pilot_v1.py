#!/usr/bin/env python3
"""Forward-only pilot for buying NO of the currently reached temperature bucket.

The observer consumes new causal transition cards, resolves the adjacent
current-NO token from the card's immutable atomic bundle, then performs one
read-only exact-token CLOB book fetch after the model card exists.  It owns no
production paper position, live, order, risk, or Telegram path.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.degree_transition_shadow_contract import taker_fee


CONTRACT_SCHEMA = "transition_current_no_pilot_contract_v1"
STATE_SCHEMA = "transition_current_no_pilot_state_v1"
ATTEMPT_SCHEMA = "transition_current_no_pilot_attempt_v1"
REPORT_SCHEMA = "transition_current_no_pilot_report_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "main_pnl_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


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


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def read_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("unsupported pilot contract")
    if contract.get("status") != "ACTIVE_FORWARD_PILOT":
        raise ValueError("pilot contract is not active")
    if contract.get("safety") != SAFETY:
        raise ValueError("pilot safety contract mismatch")
    activated = utc(contract.get("activated_at_utc"))
    if activated is None:
        raise ValueError("activation boundary missing")
    numeric = {
        "pilot_review_after_days": 7.0,
        "pilot_review_after_primary_closes": 30.0,
        "minimum_transition_probability": 0.8,
        "primary_end_to_end_seconds": 60.0,
        "sensitivity_end_to_end_seconds": 300.0,
        "maximum_book_timestamp_age_seconds": 60.0,
        "budget_usd_including_fee": 5.0,
        "fee_rate": 0.05,
    }
    for key, expected in numeric.items():
        if number(contract.get(key)) != expected:
            raise ValueError(f"unexpected {key}")
    if contract.get("entry_selection") != "FIRST_FULLY_ELIGIBLE_SIGNAL_PER_STATION_DAY":
        raise ValueError("entry selection mismatch")
    if contract.get("exit_policy") != "OFFICIAL_TOKEN_SETTLEMENT_ONLY":
        raise ValueError("exit policy mismatch")
    return contract, digest(contract)


def load_cards(path: Path) -> dict[str, dict[str, Any]]:
    state = read_json(path)
    if state.get("schema_version") != "source_lead_causal_model_state_v1":
        raise ValueError("causal model state schema mismatch")
    expected = digest({key: value for key, value in state.items() if key != "integrity_sha256"})
    if state.get("integrity_sha256") != expected:
        raise ValueError("causal model state integrity mismatch")
    return {
        str(key): dict(value)
        for key, value in (state.get("cards") or {}).items()
        if isinstance(value, dict)
    }


def load_bundle(capture_dir: Path, request_id: str) -> dict[str, Any]:
    path = capture_dir / request_id / "evidence_bundle.json.gz"
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def full_control(card: Mapping[str, Any]) -> dict[str, Any]:
    matches = [
        dict(row) for row in card.get("probability_outputs") or []
        if isinstance(row, dict) and row.get("model_role") == "FULL_CONTROL"
    ]
    return matches[0] if len(matches) == 1 else {}


def interval(row: Mapping[str, Any]) -> dict[str, Any]:
    value = row.get("bucket_interval_market_unit")
    return dict(value) if isinstance(value, dict) else {}


def contains(bounds: Mapping[str, Any], value: float) -> bool:
    low, high = number(bounds.get("low")), number(bounds.get("high"))
    return (low is None or value >= low) and (high is None or value < high)


def current_no_row(bundle: Mapping[str, Any], card: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    reasons: list[str] = []
    request = bundle.get("request") if isinstance(bundle.get("request"), dict) else {}
    ladder = bundle.get("ladder_latest") if isinstance(bundle.get("ladder_latest"), dict) else {}
    reached = number(card.get("official_reached"))
    exact = full_control(card).get("exact_next") or {}
    next_bounds = exact.get("bucket_bounds") if isinstance(exact.get("bucket_bounds"), dict) else {}
    next_low = number(next_bounds.get("low"))
    candidates = []
    for row in ladder.get("rows") or []:
        if not isinstance(row, dict) or row.get("side") != "NO" or reached is None:
            continue
        if (
            str(row.get("icao") or "").upper() == str(card.get("station") or "").upper()
            and row.get("local_date") == card.get("local_date")
            and row.get("event_slug") == card.get("event_slug")
            and contains(interval(row), reached)
        ):
            candidates.append(dict(row))
    if len(candidates) != 1:
        reasons.append("CURRENT_NO_IDENTITY_NOT_UNIQUE")
        return {}, reasons
    row = candidates[0]
    current_high = number(interval(row).get("high"))
    if current_high is None or next_low is None or abs(current_high - next_low) > 1e-7:
        reasons.append("CURRENT_NEXT_BOUNDARY_MISMATCH")
    if not str(row.get("token_id") or ""):
        reasons.append("CURRENT_NO_TOKEN_MISSING")
    if request.get("request_id") != card.get("source_request_id"):
        reasons.append("REQUEST_ID_MISMATCH")
    if request.get("station") != card.get("station") or request.get("local_date") != card.get("local_date"):
        reasons.append("REQUEST_STATION_DAY_MISMATCH")
    if number(request.get("new_max_native")) != reached:
        reasons.append("REQUEST_REACHED_MISMATCH")
    return row, reasons


def source_evidence(bundle: Mapping[str, Any], card: Mapping[str, Any]) -> tuple[datetime | None, list[str]]:
    request = bundle.get("request") if isinstance(bundle.get("request"), dict) else {}
    reasons: list[str] = []
    first_seen = utc(request.get("source_first_seen_at_utc"))
    observed = utc(request.get("observed_at_utc"))
    model_at = utc(card.get("model_recorded_at_utc"))
    passport = request.get("source_passport") if isinstance(request.get("source_passport"), dict) else {}
    authority = request.get("event_source_authority") if isinstance(request.get("event_source_authority"), dict) else {}
    if request.get("source_first_seen_status") != "PROVEN" or not request.get("source_observation_id"):
        reasons.append("SOURCE_FIRST_SEEN_UNPROVEN")
    if first_seen is None or observed is None or model_at is None or not observed <= first_seen <= model_at:
        reasons.append("SOURCE_MODEL_CLOCK_INVALID")
    if passport.get("strict_source_identity") is not True:
        reasons.append("SETTLEMENT_SOURCE_IDENTITY_UNPROVEN")
    if str(passport.get("settlement_station") or "").upper() != str(card.get("station") or "").upper():
        reasons.append("SETTLEMENT_STATION_MISMATCH")
    if authority.get("status") != "PROVEN":
        reasons.append("EVENT_SOURCE_AUTHORITY_UNPROVEN")
    if (
        str(authority.get("station") or "").upper() != str(card.get("station") or "").upper()
        or authority.get("local_date") != card.get("local_date")
    ):
        reasons.append("EVENT_SOURCE_AUTHORITY_IDENTITY_MISMATCH")
    if authority.get("market_unit") != request.get("market_unit"):
        reasons.append("EVENT_SOURCE_UNIT_MISMATCH")
    if authority.get("provider") != card.get("official_provider"):
        reasons.append("OFFICIAL_PROVIDER_MISMATCH")
    return first_seen, reasons


def levels(value: Any, *, reverse: bool = False) -> list[dict[str, float]]:
    result = []
    for row in value if isinstance(value, list) else []:
        if not isinstance(row, Mapping):
            continue
        price, size = number(row.get("price")), number(row.get("size"))
        if price is not None and size is not None and 0.0 < price <= 1.0 and size > 0.0:
            result.append({"price": price, "size": size})
    return sorted(result, key=lambda row: row["price"], reverse=reverse)


def fetch_book(target: Mapping[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    token = str(target.get("token_id") or "")
    started = datetime.now(timezone.utc)
    try:
        url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token, safe="")
        request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoCurrentNoPilot/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        received = datetime.now(timezone.utc)
        asks, bids = levels(payload.get("asks")), levels(payload.get("bids"), reverse=True)
        return {
            "request_started_at_utc": started.isoformat(),
            "received_at_utc": received.isoformat(),
            "request_duration_ms": round((received - started).total_seconds() * 1000, 3),
            "fetch_status": "ok",
            "token_id": token,
            "book_asset_id": str(payload.get("asset_id") or ""),
            "book_timestamp": payload.get("timestamp"),
            "book_hash": payload.get("hash"),
            "best_ask": asks[0]["price"] if asks else None,
            "best_bid": bids[0]["price"] if bids else None,
            "asks_top": asks[:10],
            "bids_top": bids[:10],
            "order_min_size": target.get("order_min_size"),
            "min_tick": target.get("min_tick"),
        }
    except Exception as exc:
        received = datetime.now(timezone.utc)
        return {
            "request_started_at_utc": started.isoformat(),
            "received_at_utc": received.isoformat(),
            "request_duration_ms": round((received - started).total_seconds() * 1000, 3),
            "fetch_status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "token_id": token,
            "best_ask": None,
            "best_bid": None,
            "asks_top": [],
            "bids_top": [],
            "order_min_size": target.get("order_min_size"),
            "min_tick": target.get("min_tick"),
        }


def fill_including_fee(book: Mapping[str, Any], budget: float, fee_rate: float) -> tuple[dict[str, Any], str | None]:
    if book.get("fetch_status") != "ok" or not book.get("book_hash"):
        return {}, "BOOK_UNPROVEN"
    if str(book.get("book_asset_id") or "") != str(book.get("token_id") or ""):
        return {}, "BOOK_TOKEN_MISMATCH"
    minimum = number(book.get("order_min_size"))
    if minimum is None or minimum <= 0:
        return {}, "ORDER_MINIMUM_UNPROVEN"
    asks = levels(book.get("asks_top"))
    if not asks:
        return {}, "ASK_MISSING"

    def sweep(shares: float) -> dict[str, Any] | None:
        remaining, gross, used = shares, 0.0, []
        for row in asks:
            take = min(remaining, row["size"])
            if take > 0:
                gross += take * row["price"]
                used.append({"price": row["price"], "shares": take})
                remaining -= take
            if remaining <= 1e-10:
                break
        if remaining > 1e-8:
            return None
        average = gross / shares
        fee = taker_fee(shares, average, fee_rate)
        return {"shares": shares, "gross_usd": gross, "average_ask": average, "fee_usd": fee, "total_cost_usd": gross + fee, "levels_used": used}

    minimum_fill = sweep(minimum)
    if minimum_fill is None:
        return {}, "DEPTH_BELOW_MINIMUM"
    if minimum_fill["total_cost_usd"] > budget + 1e-7:
        return {}, "BUDGET_BELOW_MINIMUM"
    maximum = sum(row["size"] for row in asks)
    maximum_fill = sweep(maximum)
    if maximum_fill is None or maximum_fill["total_cost_usd"] < budget - 1e-6:
        return {}, "DEPTH_BELOW_BUDGET"
    low, high = minimum, maximum
    for _ in range(65):
        middle = (low + high) / 2
        if sweep(middle)["total_cost_usd"] > budget:
            high = middle
        else:
            low = middle
    fill = sweep(math.floor(low * 1_000_000) / 1_000_000)
    if fill is None or fill["shares"] + 1e-9 < minimum:
        return {}, "ORDER_MINIMUM_ROUNDING"
    return fill, None


def book_age_seconds(book: Mapping[str, Any]) -> float | None:
    received = utc(book.get("received_at_utc"))
    stamp = number(book.get("book_timestamp"))
    if received is None or stamp is None:
        return None
    return received.timestamp() - stamp / 1000.0


def load_settlements(path: Path) -> dict[str, tuple[float, str]]:
    result: dict[str, tuple[float, str]] = {}
    for cached in read_json(path).values():
        if not isinstance(cached, dict):
            continue
        closed = cached.get("closed_time") or cached.get("checked_at_utc")
        if cached.get("resolution_status") == "resolved" and closed:
            for token, raw in (cached.get("token_settlements") or {}).items():
                payout = number(raw)
                if payout in {0.0, 1.0}:
                    result[str(token)] = (float(payout), str(closed))
        event = cached.get("event") if isinstance(cached.get("event"), dict) else {}
        for market in event.get("markets") or []:
            if not isinstance(market, dict) or not market.get("closed"):
                continue
            if str(market.get("umaResolutionStatus") or "").lower() != "resolved":
                continue
            closed = market.get("closedTime") or event.get("closedTime")
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                prices = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            for token, raw in zip(tokens, prices):
                payout = number(raw)
                if closed and payout in {0.0, 1.0}:
                    result[str(token)] = (float(payout), str(closed))
    return result


def initialize(cards: Mapping[str, Any], contract: Mapping[str, Any], contract_sha: str) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "contract_sha256": contract_sha,
        "activation_boundary_utc": contract["activated_at_utc"],
        "review_deadline_utc": (utc(contract["activated_at_utc"]) + timedelta(days=7)).isoformat(),
        "initialized_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_card_ids": sorted(cards),
        "seen_card_ids": sorted(cards),
        "attempts": {},
        "accepted_station_days": {"primary_60s": [], "sensitivity_300s": []},
        "pilot_frozen_at_utc": None,
        "pilot_freeze_reason": None,
        "safety": dict(SAFETY),
    }


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha: str) -> None:
    if state.get("schema_version") != STATE_SCHEMA or state.get("contract_sha256") != contract_sha:
        raise ValueError("pilot state identity mismatch")
    if state.get("activation_boundary_utc") != contract.get("activated_at_utc"):
        raise ValueError("pilot activation boundary mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("pilot state safety mismatch")
    expected = digest({key: value for key, value in state.items() if key != "integrity_sha256"})
    if state.get("integrity_sha256") != expected:
        raise ValueError("pilot state integrity mismatch")


def settled_entry(attempt: Mapping[str, Any], branch: str) -> bool:
    return (attempt.get("branches") or {}).get(branch, {}).get("settlement_pnl_usd") is not None


def refresh_settlements(state: dict[str, Any], settlements: Mapping[str, tuple[float, str]]) -> None:
    for attempt in state.get("attempts", {}).values():
        for branch in (attempt.get("branches") or {}).values():
            if branch.get("entry_status") != "PAPER_ENTRY" or branch.get("settlement_pnl_usd") is not None:
                continue
            token = str(attempt.get("current_no_token_id") or "")
            if token not in settlements:
                continue
            payout, closed = settlements[token]
            fill = branch["fill"]
            branch["official_payout"] = payout
            branch["official_at_utc"] = closed
            branch["settlement_pnl_usd"] = round(fill["shares"] * payout - fill["total_cost_usd"], 9)
        attempt["integrity_sha256"] = digest({
            key: value for key, value in attempt.items() if key != "integrity_sha256"
        })


def branch_summary(attempts: Iterable[Mapping[str, Any]], branch: str) -> dict[str, Any]:
    entries = [a for a in attempts if (a.get("branches") or {}).get(branch, {}).get("entry_status") == "PAPER_ENTRY"]
    closed = [(a, a["branches"][branch]["settlement_pnl_usd"]) for a in entries if settled_entry(a, branch)]
    values = [float(value) for _, value in closed]
    positive = sorted((value for value in values if value > 0), reverse=True)
    gross_loss = -sum(value for value in values if value < 0)
    return {
        "entries": len(entries),
        "closed": len(closed),
        "pending": len(entries) - len(closed),
        "wins": sum(value > 0 for value in values),
        "losses": sum(value < 0 for value in values),
        "invested_usd": round(sum(a["branches"][branch]["fill"]["total_cost_usd"] for a in entries), 6),
        "net_pnl_usd": round(sum(values), 6),
        "gross_profit_usd": round(sum(positive), 6),
        "gross_loss_usd": round(gross_loss, 6),
        "profit_factor": round(sum(positive) / gross_loss, 6) if gross_loss else None,
        "pnl_without_largest_usd": round(sum(values) - sum(positive[:1]), 6),
        "pnl_without_top3_usd": round(sum(values) - sum(positive[:3]), 6),
        "calendar_days_with_closed_entries": len({a.get("local_date") for a, _ in closed}),
    }


def report(state: Mapping[str, Any], contract: Mapping[str, Any], *, generated: datetime, new_attempts: int) -> dict[str, Any]:
    attempts = list((state.get("attempts") or {}).values())
    primary = branch_summary(attempts, "primary_60s")
    due = bool(state.get("pilot_frozen_at_utc"))
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": generated.isoformat(),
        "status": "PILOT_REVIEW_DUE" if due else "COLLECTING_FORWARD_EVIDENCE",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "review_deadline_utc": state.get("review_deadline_utc"),
        "review_trigger": state.get("pilot_freeze_reason"),
        "new_attempts": new_attempts,
        "attempts": len(attempts),
        "rejection_reasons": dict(Counter(reason for a in attempts for reason in a.get("reasons") or [])),
        "primary_rejection_reasons": dict(Counter(
            reason for a in attempts
            for reason in ((a.get("branches") or {}).get("primary_60s") or {}).get("reasons") or []
        )),
        "sensitivity_rejection_reasons": dict(Counter(
            reason for a in attempts
            for reason in ((a.get("branches") or {}).get("sensitivity_300s") or {}).get("reasons") or []
        )),
        "primary_60s": primary,
        "sensitivity_300s": branch_summary(attempts, "sensitivity_300s"),
        "days_remaining": max(0.0, round((utc(state["review_deadline_utc"]) - generated).total_seconds() / 86400, 3)),
        "primary_closes_remaining": max(0, int(contract["pilot_review_after_primary_closes"]) - primary["closed"]),
        "interpretation": "Diagnostic stop at 7 days or 30 primary closes. Profit is not proven by reaching either threshold.",
        "safety": dict(SAFETY),
    }


def markdown(value: Mapping[str, Any]) -> str:
    primary, sensitivity = value["primary_60s"], value["sensitivity_300s"]
    return "\n".join([
        "# CURRENT NO TRANSITION PILOT V1",
        "",
        f"Статус: **{value['status']}**",
        f"Активация: `{value['activation_boundary_utc']}`",
        f"Диагностическая остановка: `{value['review_deadline_utc']}` или 30 закрытых основных входов.",
        "",
        "| Ветка | Входы | Закрыто | W/L | PnL | Без крупнейшего | Без top-3 |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f"| ≤60с | {primary['entries']} | {primary['closed']} | {primary['wins']}/{primary['losses']} | ${primary['net_pnl_usd']:.2f} | ${primary['pnl_without_largest_usd']:.2f} | ${primary['pnl_without_top3_usd']:.2f} |",
        f"| ≤300с sensitivity | {sensitivity['entries']} | {sensitivity['closed']} | {sensitivity['wins']}/{sensitivity['losses']} | ${sensitivity['net_pnl_usd']:.2f} | ${sensitivity['pnl_without_largest_usd']:.2f} | ${sensitivity['pnl_without_top3_usd']:.2f} |",
        "",
        f"Попыток: **{value['attempts']}**. Осталось до раннего обзора: **{value['days_remaining']:.2f} дня** или **{value['primary_closes_remaining']} закрытий**.",
        "",
        "Только shadow/paper evidence. Реальные ордера, live, risk, Telegram и основной PnL не изменяются.",
        "",
    ])


def process_card(card_id: str, card: Mapping[str, Any], bundle: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    reasons: list[str] = []
    model = full_control(card)
    probability = number(model.get("calibrated_p_next"))
    model_at = utc(card.get("model_recorded_at_utc"))
    if card.get("schema_version") != "source_lead_causal_model_card_v1":
        reasons.append("CARD_SCHEMA_MISMATCH")
    if model_at is None or model_at < utc(contract["activated_at_utc"]):
        reasons.append("CARD_OUTSIDE_FORWARD_BOUNDARY")
    if probability is None or probability < float(contract["minimum_transition_probability"]):
        reasons.append("TRANSITION_PROBABILITY_BELOW_80")
    if model.get("model_version") != "transition_pnext_full_control_v1":
        reasons.append("FULL_CONTROL_MODEL_IDENTITY_MISMATCH")
    if (model.get("safety") or {}).get("paper_only") is not True:
        reasons.append("MODEL_SAFETY_UNPROVEN")
    if bundle.get("schema_version") != "station_max_jump_atomic_evidence_bundle_v1":
        reasons.append("ATOMIC_BUNDLE_UNPROVEN")
    if (bundle.get("validation") or {}).get("status") != "PROVEN":
        reasons.append("ATOMIC_VALIDATION_UNPROVEN")
    first_seen, source_reasons = source_evidence(bundle, card)
    reasons.extend(source_reasons)
    current_no, identity_reasons = current_no_row(bundle, card)
    reasons.extend(identity_reasons)
    book = fetch_book(current_no) if current_no else {}
    received = utc(book.get("received_at_utc"))
    if model_at is None or received is None or received < model_at:
        reasons.append("BOOK_NOT_AFTER_MODEL")
    end_to_end = (received - first_seen).total_seconds() if received and first_seen else None
    age = book_age_seconds(book)
    if age is None or not 0.0 <= age <= float(contract["maximum_book_timestamp_age_seconds"]):
        reasons.append("BOOK_TIMESTAMP_STALE_OR_UNPROVEN")
    fill, fill_reason = fill_including_fee(book, float(contract["budget_usd_including_fee"]), float(contract["fee_rate"]))
    if fill_reason:
        reasons.append(fill_reason)
    total_price = fill.get("total_cost_usd", 0.0) / fill.get("shares", 1.0) if fill else None
    if probability is None or total_price is None or probability <= total_price:
        reasons.append("NO_POSITIVE_MODEL_VALUE")
    common_eligible = not reasons
    branches = {}
    for branch, limit in (("primary_60s", 60.0), ("sensitivity_300s", 300.0)):
        branch_reasons = list(reasons)
        if end_to_end is None or not 0.0 <= end_to_end <= limit:
            branch_reasons.append("END_TO_END_WINDOW_MISSED")
        eligible = common_eligible and not branch_reasons
        branches[branch] = {
            "entry_status": "PAPER_ENTRY" if eligible else "OBSERVATION_ONLY",
            "reasons": sorted(set(branch_reasons)),
            "fill": fill if eligible else None,
            "official_payout": None,
            "official_at_utc": None,
            "settlement_pnl_usd": None,
        }
    attempt = {
        "schema_version": ATTEMPT_SCHEMA,
        "attempt_id": digest({"card_id": card_id, "received": book.get("received_at_utc")}),
        "card_id": card_id,
        "source_request_id": card.get("source_request_id"),
        "station": card.get("station"),
        "local_date": card.get("local_date"),
        "station_day_id": f"{card.get('station')}|{card.get('local_date')}",
        "event_slug": card.get("event_slug"),
        "current_reached": card.get("official_reached"),
        "next_target": card.get("target"),
        "current_no_token_id": current_no.get("token_id"),
        "current_no_bucket_label": current_no.get("bucket_label"),
        "current_no_interval": interval(current_no),
        "next_yes_token_id": card.get("exact_token_id"),
        "next_yes_interval": (model.get("exact_next") or {}).get("bucket_bounds"),
        "source_observation_id": (bundle.get("request") or {}).get("source_observation_id"),
        "source_observed_at_utc": (bundle.get("request") or {}).get("observed_at_utc"),
        "source_first_seen_at_utc": first_seen.isoformat() if first_seen else None,
        "model_recorded_at_utc": card.get("model_recorded_at_utc"),
        "book_received_at_utc": book.get("received_at_utc"),
        "end_to_end_seconds": round(end_to_end, 6) if end_to_end is not None else None,
        "book_timestamp_age_seconds": round(age, 6) if age is not None else None,
        "transition_probability": probability,
            "full_cost_per_share": total_price,
        "atomic_pre_model_book": {
            key: current_no.get(key) for key in (
                "captured_at_utc", "received_at_utc", "book_timestamp", "book_hash",
                "best_ask", "best_bid", "asks_top", "bids_top", "order_min_size",
                "min_tick", "capture_generation_id",
            )
        },
        "book": book,
        "reasons": sorted(set(reasons)),
        "branches": branches,
        "safety": dict(SAFETY),
        "recorded_at_utc": now.isoformat(),
    }
    attempt["integrity_sha256"] = digest(attempt)
    return attempt


def run(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_sha = read_contract(args.config)
    cards = load_cards(args.card_state)
    now = datetime.now(timezone.utc)
    if args.state.exists():
        state = read_json(args.state)
        validate_state(state, contract, contract_sha)
    else:
        state = initialize(cards, contract, contract_sha)
        atomic_json(args.state, state)
    settlements = load_settlements(args.settlement_cache)
    refresh_settlements(state, settlements)
    primary_closed = sum(settled_entry(a, "primary_60s") for a in state["attempts"].values())
    if not state.get("pilot_frozen_at_utc"):
        if primary_closed >= int(contract["pilot_review_after_primary_closes"]):
            state["pilot_frozen_at_utc"] = now.isoformat()
            state["pilot_freeze_reason"] = "PRIMARY_30_CLOSES_REACHED"
        elif now >= utc(state["review_deadline_utc"]):
            state["pilot_frozen_at_utc"] = now.isoformat()
            state["pilot_freeze_reason"] = "SEVEN_DAY_REVIEW_DEADLINE_REACHED"
    new_rows = []
    if not state.get("pilot_frozen_at_utc"):
        seen = set(state.get("seen_card_ids") or [])
        candidates = [(key, card) for key, card in cards.items() if key not in seen]
        candidates.sort(key=lambda item: item[1].get("model_recorded_at_utc") or "")
        for card_id, card in candidates[: args.limit]:
            state["seen_card_ids"].append(card_id)
            bundle = load_bundle(args.capture_dir, str(card.get("source_request_id") or ""))
            attempt = process_card(card_id, card, bundle, contract)
            station_day = attempt["station_day_id"]
            for branch in ("primary_60s", "sensitivity_300s"):
                accepted = set(state["accepted_station_days"][branch])
                if attempt["branches"][branch]["entry_status"] == "PAPER_ENTRY":
                    if station_day in accepted:
                        attempt["branches"][branch].update(entry_status="OBSERVATION_ONLY", fill=None)
                        attempt["branches"][branch]["reasons"].append("STATION_DAY_ALREADY_ACCEPTED")
                    else:
                        state["accepted_station_days"][branch].append(station_day)
            attempt["integrity_sha256"] = digest({
                key: value for key, value in attempt.items() if key != "integrity_sha256"
            })
            state["attempts"][attempt["attempt_id"]] = attempt
            new_rows.append(attempt)
    state["seen_card_ids"] = sorted(set(state.get("seen_card_ids") or []))
    state["accepted_station_days"] = {key: sorted(set(value)) for key, value in state["accepted_station_days"].items()}
    state["updated_at_utc"] = now.isoformat()
    state["integrity_sha256"] = digest({key: value for key, value in state.items() if key != "integrity_sha256"})
    value = report(state, contract, generated=now, new_attempts=len(new_rows))
    atomic_json(args.state, state)
    append_jsonl(args.journal, new_rows)
    atomic_json(args.report, value)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.write_text(markdown(value), encoding="utf-8")
    return value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--card-state", type=Path, required=True)
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=8)
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, sort_keys=True))
