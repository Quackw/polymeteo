"""Isolated forward-only FAST versus authoritative source divergence shadow."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Mapping, Sequence


CONTRACT_SCHEMA = "source_divergence_shadow_contract_v1"
STATE_SCHEMA = "source_divergence_shadow_state_v1"
EVENT_SCHEMA = "source_divergence_shadow_event_v1"
REPORT_SCHEMA = "source_divergence_shadow_report_v1"


def mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def state_digest(state: Mapping[str, Any]) -> str:
    return digest({k: v for k, v in state.items() if k != "integrity_sha256"})


def validate_contract(contract: Mapping[str, Any]) -> datetime:
    safety = mapping(contract.get("safety"))
    boundary = instant(contract.get("activated_at_utc"))
    forbidden = (
        "transition_v2_influence", "main_reached_mutations", "main_owner_mutations",
        "main_position_mutations", "main_pnl_influence", "live_trading_enabled",
        "real_orders_enabled", "production_risk_enabled", "telegram_sent",
    )
    valid = (
        contract.get("schema_version") == CONTRACT_SCHEMA
        and contract.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and contract.get("mode") == "SHADOW_ONLY_FAST_VS_AUTHORITATIVE"
        and contract.get("fast_provider") == "WU"
        and boundary is not None
        and all(safety.get(key) is False for key in forbidden)
    )
    if not valid:
        raise ValueError("SOURCE_DIVERGENCE_SHADOW_CONTRACT_INVALID")
    return boundary


def new_state(contract: Mapping[str, Any]) -> dict[str, Any]:
    boundary = validate_contract(contract)
    state = {
        "schema_version": STATE_SCHEMA,
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": boundary.isoformat(),
        "events": {},
        "case_index": {},
        "processed_observation_keys": [],
    }
    state["integrity_sha256"] = state_digest(state)
    return state


def seal_state(state: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(state))
    result["integrity_sha256"] = state_digest(result)
    return result


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    validate_contract(contract)
    if (
        state.get("schema_version") != STATE_SCHEMA
        or state.get("contract_id") != contract.get("contract_id")
        or state.get("integrity_sha256") != state_digest(state)
    ):
        raise ValueError("SOURCE_DIVERGENCE_SHADOW_STATE_INVALID")


def fast_source_identity(fast: Mapping[str, Any], *, station: str,
                         local_date: str, unit: str) -> tuple[str, str, dict[str, Any]]:
    observed = instant(fast.get("observed_at_utc"))
    source_epoch = number(fast.get("obs_epoch"))
    source_time = (
        datetime.fromtimestamp(source_epoch, tz=timezone.utc)
        if source_epoch is not None else None
    )
    evidence = {
        "provider": "WU",
        "station": str(fast.get("station") or "").upper(),
        "variable": "daily_max_temperature",
        "unit": str(fast.get("native_unit") or "").upper(),
        "local_date": str(
            fast.get("market_date") or fast.get("observed_local_date") or ""
        ),
        "observed_at_utc": fast.get("observed_at_utc"),
        "source_timestamp_epoch": source_epoch,
        "source_timestamp_at_utc": source_time.isoformat() if source_time else None,
    }
    valid = (
        evidence["station"] == station
        and evidence["local_date"] == local_date
        and evidence["unit"] == unit
        and "wunderground" in str(fast.get("source") or "").lower()
        and observed is not None
        and source_time is not None
        and abs((observed - source_time).total_seconds()) <= 5
    )
    return (
        ("PROVEN", "fast_provider_station_variable_unit_date_and_source_clock_exact", evidence)
        if valid else
        ("FAST_SOURCE_IDENTITY_UNPROVEN", "fast_provider_station_variable_unit_date_or_source_clock_unproven", evidence)
    )


def comparison_semantics(fast: Mapping[str, Any], authority: Mapping[str, Any],
                         source_contract: Mapping[str, Any]) -> tuple[str, str, dict[str, Any]]:
    fast_max, auth_max = fast_value(fast), authoritative_value(authority)
    rule = str(source_contract.get("passport_bucket_rule") or "")
    unit = str(authority.get("market_unit") or "").upper()
    whole_degree = (
        rule == "reported_whole_degree"
        and fast_max is not None and auth_max is not None
        and float(fast_max).is_integer() and float(auth_max).is_integer()
    )
    evidence = {
        "station": str(authority.get("station") or "").upper(),
        "local_date": str(authority.get("local_date") or ""),
        "variable": "daily_max_temperature",
        "unit": unit,
        "market_bucket_rule": rule,
        "fast_native_value": fast_max,
        "authoritative_native_value": auth_max,
        "comparison_values": [fast_max, auth_max],
    }
    if whole_degree:
        return "PROVEN", "same_station_day_variable_unit_and_whole_degree_bucket_semantics", evidence
    return "VALUE_SEMANTICS_UNPROVEN", "rounding_or_market_bucket_semantics_not_exact", evidence


def independent_case_key(station: str, local_date: str, event_slug: str) -> str:
    return f"{station.upper()}|{local_date}|{event_slug}"


def source_identities(fast: Mapping[str, Any], authority: Mapping[str, Any],
                      source_contract: Mapping[str, Any]) -> tuple[str, str]:
    station = str(authority.get("station") or "").upper()
    local_date = str(authority.get("local_date") or "")
    unit = str(authority.get("market_unit") or "").upper()
    auth = mapping(authority.get("source_authority"))
    fast_status, fast_reason, _fast_evidence = fast_source_identity(
        fast, station=station, local_date=local_date, unit=unit,
    )
    authoritative_ok = (
        source_contract.get("settlement_identity_ready") is True
        and source_contract.get("settlement_identity_status") == "MATCH"
        and str(source_contract.get("icao") or "").upper() == station
        and str(source_contract.get("local_date") or "") == local_date
        and str(source_contract.get("market_unit") or "").upper() == unit
        and "temp" in str(
            source_contract.get("resolution_table_or_field")
            or source_contract.get("rule_excerpt") or ""
        ).lower()
        and str(auth.get("intraday_identity_status") or "") == "PROVEN"
        and str(auth.get("intraday_station") or "").upper() == station
        and str(auth.get("intraday_local_date") or "") == local_date
        and str(auth.get("intraday_native_unit") or "").upper() == unit
        and auth.get("retained_high_water_identity_proven") is True
    )
    if fast_status != "PROVEN":
        return fast_status, fast_reason
    if not authoritative_ok:
        return "SOURCE_IDENTITY_UNPROVEN", "authoritative_provider_station_variable_unit_or_date_unproven"
    provider = str(source_contract.get("polymarket_resolution_family") or "")
    if not provider or provider == "WU":
        return "NO_DIVERGENCE_CONTROL", "fast_is_authoritative_or_provider_missing"
    return "PROVEN", "fast_and_authoritative_identities_exact"


def authoritative_value(authority: Mapping[str, Any]) -> float | None:
    auth = mapping(authority.get("source_authority"))
    return number(auth.get("intraday_station_day_max_native"))


def fast_value(fast: Mapping[str, Any]) -> float | None:
    return number(fast.get("effective_local_day_max_native"))


def market_bucket_value(label: Any) -> float | None:
    text = str(label or "")
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*°?\s*[CF]?", text, re.I)
    return number(match.group(1)) if match else None


def select_relevant_markets(markets: Sequence[Mapping[str, Any]], values: Sequence[float]) -> list[dict[str, Any]]:
    wanted = {float(value) for value in values}
    selected = []
    for market in markets:
        value = market_bucket_value(market.get("groupItemTitle") or market.get("question"))
        if value in wanted:
            tokens = market.get("clobTokenIds") or []
            if isinstance(tokens, str):
                try:
                    tokens = json.loads(tokens)
                except json.JSONDecodeError:
                    tokens = []
            if not isinstance(tokens, list) or not tokens:
                continue
            selected.append({
                "bucket": value,
                "question": market.get("question"),
                "condition_id": market.get("conditionId") or market.get("condition_id"),
                "yes_token_id": str(tokens[0]),
            })
    return sorted(selected, key=lambda row: row["bucket"])


def normalize_book(book: Mapping[str, Any], market: Mapping[str, Any], *, captured_at_utc: str) -> dict[str, Any]:
    bids = list(book.get("bids") or [])
    asks = list(book.get("asks") or [])
    def price(row: Any) -> float | None:
        return number(mapping(row).get("price"))
    def size(row: Any) -> float:
        return number(mapping(row).get("size")) or 0.0
    bid_prices = [p for p in (price(row) for row in bids) if p is not None]
    ask_prices = [p for p in (price(row) for row in asks) if p is not None]
    snapshot = {
        "bucket": market.get("bucket"),
        "token_id": market.get("yes_token_id"),
        "asset_id": book.get("asset_id"),
        "condition_id": market.get("condition_id"),
        "captured_at_utc": captured_at_utc,
        "exchange_timestamp": book.get("timestamp"),
        "best_bid": max(bid_prices) if bid_prices else None,
        "best_ask": min(ask_prices) if ask_prices else None,
        "bid_depth": sum(size(row) for row in bids),
        "ask_depth": sum(size(row) for row in asks),
        "bids": deepcopy(bids),
        "asks": deepcopy(asks),
        "min_order_size": number(book.get("min_order_size")),
        "tick_size": number(book.get("tick_size")),
    }
    snapshot["book_hash"] = digest(snapshot)
    return snapshot


def open_event(*, fast: Mapping[str, Any], authority: Mapping[str, Any],
               source_contract: Mapping[str, Any], snapshots: Sequence[Mapping[str, Any]],
               opened_at_utc: str) -> dict[str, Any]:
    station = str(authority.get("station") or "").upper()
    local_date = str(authority.get("local_date") or "")
    fast_max = fast_value(fast)
    auth_max = authoritative_value(authority)
    first_seen = str(fast.get("effective_local_day_max_first_seen_utc") or fast.get("observed_at_utc") or "")
    event_id = digest({"contract": source_contract.get("contract_hash"), "station": station,
                       "local_date": local_date, "fast_value": fast_max, "first_seen": first_seen})
    case_key = independent_case_key(
        station, local_date, str(source_contract.get("event_slug") or ""),
    )
    _fast_status, _fast_reason, fast_identity = fast_source_identity(
        fast, station=station, local_date=local_date,
        unit=str(authority.get("market_unit") or "").upper(),
    )
    _semantic_status, _semantic_reason, semantic_evidence = comparison_semantics(
        fast, authority, source_contract,
    )
    return {
        "schema_version": EVENT_SCHEMA,
        "event_id": event_id,
        "independent_case_key": case_key,
        "proof_eligible": True,
        "evidence_scope": "POST_BOUNDARY_FULL_IDENTITY",
        "status": "SOURCE_DIVERGENCE_OPEN",
        "station": station,
        "city": authority.get("city"),
        "local_date": local_date,
        "unit": authority.get("market_unit"),
        "fast_provider": "WU",
        "authoritative_provider": source_contract.get("polymarket_resolution_family"),
        "fast_value": fast_max,
        "authoritative_value_at_open": auth_max,
        "divergence": (fast_max - auth_max) if fast_max is not None and auth_max is not None else None,
        "fast_first_seen_at_utc": first_seen,
        "opened_at_utc": opened_at_utc,
        "authoritative_confirmed_at_utc": None,
        "fast_lead_seconds": None,
        "source_identity": {
            "fast": fast_identity,
            "authoritative": {"provider": source_contract.get("polymarket_resolution_family"),
                              "station": source_contract.get("declared_station_code"),
                              "variable": "daily_max_temperature", "unit": source_contract.get("market_unit"),
                              "local_date": source_contract.get("local_date")},
        },
        "comparison_semantics": semantic_evidence,
        "fast_updates": [],
        "market_identity": {"event_slug": source_contract.get("event_slug"),
                            "event_url": source_contract.get("event_url"),
                            "contract_hash": source_contract.get("contract_hash"),
                            "timezone": source_contract.get("configured_timezone")},
        "snapshots": [{"checkpoint": "FAST_OPEN", "captured_at_utc": opened_at_utc,
                       "books": deepcopy(list(snapshots))}],
        "shadow_economics": {"label": "SHADOW ONLY", "hypothetical_pnl_usd": None},
        "market_reaction": None,
        "post_confirmation_complete": False,
        "trading_mutations": 0,
    }


def advance_event(event: Mapping[str, Any], authority: Mapping[str, Any],
                  snapshots: Sequence[Mapping[str, Any]], *, observed_at_utc: str,
                  day_ended: bool = False) -> dict[str, Any]:
    result = deepcopy(dict(event))
    if result.get("status") == "SOURCE_DIVERGENCE_CONFIRMED":
        confirmed, observed = instant(result.get("authoritative_confirmed_at_utc")), instant(observed_at_utc)
        elapsed = max(0.0, (observed - confirmed).total_seconds()) if confirmed and observed else None
        if elapsed is not None and elapsed <= 900:
            result.setdefault("snapshots", []).append({
                "checkpoint": f"POST_CONFIRMATION_{int(elapsed)}S",
                "captured_at_utc": observed_at_utc,
                "books": deepcopy(list(snapshots)),
            })
        if elapsed is not None and elapsed >= 900:
            result["post_confirmation_complete"] = True
        return result
    if result.get("status") not in {"SOURCE_DIVERGENCE_OPEN", "SOURCE_DIVERGENCE_PENDING"}:
        return result
    current = authoritative_value(authority)
    checkpoint = "POLL"
    if current is not None and number(result.get("fast_value")) is not None and current >= float(result["fast_value"]):
        result["status"] = "SOURCE_DIVERGENCE_CONFIRMED"
        result["authoritative_confirmed_at_utc"] = observed_at_utc
        start, end = instant(result.get("fast_first_seen_at_utc")), instant(observed_at_utc)
        result["fast_lead_seconds"] = max(0.0, (end - start).total_seconds()) if start and end else None
        checkpoint = "AUTHORITATIVE_CONFIRMED"
        opened = mapping((result.get("snapshots") or [{}])[0])
        open_books = {str(row.get("token_id")): row for row in opened.get("books") or []}
        reactions = []
        for current_book in snapshots:
            original = mapping(open_books.get(str(current_book.get("token_id"))))
            open_mid = None
            current_mid = None
            if number(original.get("best_bid")) is not None and number(original.get("best_ask")) is not None:
                open_mid = (float(original["best_bid"]) + float(original["best_ask"])) / 2
            if number(current_book.get("best_bid")) is not None and number(current_book.get("best_ask")) is not None:
                current_mid = (float(current_book["best_bid"]) + float(current_book["best_ask"])) / 2
            reactions.append({
                "bucket": current_book.get("bucket"), "token_id": current_book.get("token_id"),
                "open_bid": original.get("best_bid"), "confirmed_bid": current_book.get("best_bid"),
                "open_ask": original.get("best_ask"), "confirmed_ask": current_book.get("best_ask"),
                "open_midpoint": open_mid, "confirmed_midpoint": current_mid,
                "midpoint_change": current_mid - open_mid if current_mid is not None and open_mid is not None else None,
                "open_ask_depth": original.get("ask_depth"),
                "confirmed_ask_depth": current_book.get("ask_depth"),
            })
        result["market_reaction"] = {
            "fast_window_seconds": result.get("fast_lead_seconds"),
            "buckets": reactions,
        }
    elif day_ended:
        result["status"] = "SOURCE_DIVERGENCE_REJECTED"
        checkpoint = "DAY_END_REJECTED"
    else:
        result["status"] = "SOURCE_DIVERGENCE_PENDING"
    result.setdefault("snapshots", []).append({"checkpoint": checkpoint,
                                                "captured_at_utc": observed_at_utc,
                                                "books": deepcopy(list(snapshots))})
    return result


def build_report(state: Mapping[str, Any], *, generated_at_utc: str) -> dict[str, Any]:
    all_events = list(mapping(state.get("events")).values())
    events = [row for row in all_events if row.get("proof_eligible") is True]
    counts = {status: sum(row.get("status") == status for row in events) for status in (
        "SOURCE_DIVERGENCE_OPEN", "SOURCE_DIVERGENCE_PENDING",
        "SOURCE_DIVERGENCE_CONFIRMED", "SOURCE_DIVERGENCE_REJECTED")}
    leads = [number(row.get("fast_lead_seconds")) for row in events if number(row.get("fast_lead_seconds")) is not None]
    return {
        "schema_version": REPORT_SCHEMA,
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "generated_at_utc": generated_at_utc,
        "event_count": len(events),
        "diagnostic_event_count": len(all_events) - len(events),
        "independent_station_days": len({row.get("independent_case_key") for row in events}),
        "counts": counts,
        "median_fast_lead_seconds": sorted(leads)[len(leads) // 2] if leads else None,
        "trading_mutations": 0,
        "main_strategy_influence": False,
        "shadow_economics_label": "SHADOW ONLY",
    }
