#!/usr/bin/env python3
"""Run isolated source-divergence observation and market-reaction shadow."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Mapping
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.source_divergence_shadow_v1 import (
    advance_event, authoritative_value, build_report, fast_value, mapping,
    new_state, normalize_book, open_event, seal_state, select_relevant_markets,
    source_identities, validate_contract, validate_state,
)
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json
from work.run_transition_natural_paper_lifecycle_v1 import fetch_exact_book


def fetch_event(slug: str, *, timeout: float = 10.0) -> Mapping[str, Any]:
    query = urllib.parse.urlencode({"slug": slug})
    req = urllib.request.Request(
        "https://gamma-api.polymarket.com/events?" + query,
        headers={"User-Agent": "PolymeteoSourceDivergenceShadow/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], Mapping):
        return payload[0]
    raise ValueError("EXACT_EVENT_NOT_FOUND_OR_AMBIGUOUS")


def contract_rows(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    result = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""),
               str(row.get("event_slug") or ""))
        if all(key) and key not in result:
            result[key] = row
        elif key in result:
            result[key] = {}
    return result


def authority_rows(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    return {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or ""),
         str(row.get("event_slug") or "")): row
        for row in payload.get("rows") or [] if isinstance(row, Mapping)
    }


def capture(markets: list[Mapping[str, Any]], *, now: str,
            book_fetcher: Callable[[str], Mapping[str, Any]]) -> list[dict[str, Any]]:
    books = []
    for market in markets:
        raw = book_fetcher(str(market["yes_token_id"]))
        books.append(normalize_book(raw, market, captured_at_utc=now))
    return books


def run(*, wu_current_path: Path, authority_audit_path: Path, source_contract_path: Path,
        contract_path: Path, state_path: Path, receipt_journal: Path,
        lifecycle_journal: Path, report_path: Path, daily_report_path: Path,
        recorded_at_utc: str | None = None, event_fetcher=fetch_event,
        book_fetcher=fetch_exact_book) -> dict[str, Any]:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    now_dt = datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(timezone.utc)
    contract = read_json(contract_path)
    boundary = validate_contract(contract)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    validate_state(state, contract)
    wu = read_json(wu_current_path)
    authorities = authority_rows(read_json(authority_audit_path))
    contracts = contract_rows(read_json(source_contract_path))
    stations = mapping(wu.get("stations"))
    receipts: list[dict[str, Any]] = []
    lifecycle: list[dict[str, Any]] = []

    for key, authority in sorted(authorities.items()):
        station, local_date, slug = key
        fast = mapping(stations.get(station))
        source_contract = mapping(contracts.get(key))
        identity_status, identity_reason = source_identities(fast, authority, source_contract)
        fast_max, auth_max = fast_value(fast), authoritative_value(authority)
        first_seen = str(fast.get("effective_local_day_max_first_seen_utc") or fast.get("observed_at_utc") or "")
        observation_key = f"{station}|{local_date}|{fast_max}|{first_seen}"
        if not fast or not first_seen:
            continue
        first_dt = datetime.fromisoformat(first_seen.replace("Z", "+00:00")).astimezone(timezone.utc)
        if first_dt <= boundary or observation_key in set(state.get("processed_observation_keys") or []):
            continue
        if identity_status != "PROVEN" or fast_max is None or auth_max is None or fast_max <= auth_max:
            receipts.append({
                "schema_version": "source_divergence_shadow_receipt_v1",
                "observation_key": observation_key,
                "status": "OBSERVATION_ONLY",
                "reason_code": identity_status if identity_status != "PROVEN" else "NO_FAST_ABOVE_AUTHORITATIVE",
                "diagnostic": identity_reason,
                "trading_mutations": 0,
            })
            state.setdefault("processed_observation_keys", []).append(observation_key)
            continue
        try:
            event = event_fetcher(slug)
            markets = select_relevant_markets(event.get("markets") or [], [auth_max, fast_max, fast_max + 1])
            if {row["bucket"] for row in markets} != {float(auth_max), float(fast_max), float(fast_max + 1)}:
                raise ValueError("RELEVANT_BUCKET_SET_INCOMPLETE")
            books = capture(markets, now=now, book_fetcher=book_fetcher)
            divergence = open_event(fast=fast, authority=authority, source_contract=source_contract,
                                    snapshots=books, opened_at_utc=now)
            state.setdefault("events", {})[divergence["event_id"]] = divergence
            status, reason = "SOURCE_DIVERGENCE_OPEN", "FAST_ABOVE_AUTHORITATIVE_ATOMIC_BOOK_PROVEN"
            event_id = divergence["event_id"]
        except Exception as exc:
            status, reason, event_id = "NEEDS_EVIDENCE", f"{type(exc).__name__}:{exc}", None
        receipts.append({
            "schema_version": "source_divergence_shadow_receipt_v1",
            "observation_key": observation_key, "event_id": event_id,
            "status": status, "reason_code": reason, "trading_mutations": 0,
        })
        state.setdefault("processed_observation_keys", []).append(observation_key)

    for event_id, event in list(mapping(state.get("events")).items()):
        if event.get("status") not in {
            "SOURCE_DIVERGENCE_OPEN", "SOURCE_DIVERGENCE_PENDING",
            "SOURCE_DIVERGENCE_CONFIRMED",
        } or event.get("post_confirmation_complete") is True:
            continue
        key = (str(event.get("station")), str(event.get("local_date")),
               str(mapping(event.get("market_identity")).get("event_slug")))
        authority = mapping(authorities.get(key))
        if not authority:
            continue
        try:
            markets = [{"bucket": book.get("bucket"), "yes_token_id": book.get("token_id"),
                        "condition_id": book.get("condition_id")}
                       for book in (event.get("snapshots") or [])[0].get("books") or []]
            books = capture(markets, now=now, book_fetcher=book_fetcher)
        except Exception:
            books = []
        timezone_name = str(mapping(event.get("market_identity")).get("timezone") or "UTC")
        try:
            local_today = now_dt.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        except Exception:
            local_today = now_dt.date().isoformat()
        day_ended = local_today > str(event.get("local_date"))
        updated = advance_event(event, authority, books, observed_at_utc=now, day_ended=day_ended)
        state["events"][event_id] = updated
        lifecycle.append({
            "schema_version": "source_divergence_shadow_lifecycle_v1",
            "event_id": event_id, "status": updated.get("status"),
            "authoritative_value": authoritative_value(authority),
            "fast_lead_seconds": updated.get("fast_lead_seconds"),
            "recorded_at_utc": now, "trading_mutations": 0,
        })

    state = seal_state(state)
    validate_state(state, contract)
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, receipts)
    append_jsonl(lifecycle_journal, lifecycle)
    report = build_report(state, generated_at_utc=now)
    report["new_receipts"] = len(receipts)
    report["new_lifecycle_rows"] = len(lifecycle)
    report["input_coverage"] = {
        "wu_current_present": wu_current_path.exists(),
        "authority_audit_present": authority_audit_path.exists(),
        "source_contract_present": source_contract_path.exists(),
        "authority_rows": len(authorities), "contract_rows": len(contracts),
        "status": "PROVEN" if authorities and contracts and stations else "BROKEN",
    }
    atomic_json(report_path, report)
    daily_report_path.parent.mkdir(parents=True, exist_ok=True)
    daily_report_path.write_text(
        "# Source Divergence Shadow V1\n\n"
        f"- Status: `{report['status']}`\n"
        f"- Events / station-days: `{report['event_count']}` / `{report['independent_station_days']}`\n"
        f"- Counts: `{json.dumps(report['counts'], sort_keys=True)}`\n"
        f"- Trading mutations: `0`\n- Economics: `SHADOW ONLY`\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wu-current", type=Path, required=True)
    parser.add_argument("--authority-audit", type=Path, required=True)
    parser.add_argument("--source-contract", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--receipt-journal", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--daily-report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        wu_current_path=args.wu_current, authority_audit_path=args.authority_audit,
        source_contract_path=args.source_contract, contract_path=args.contract,
        state_path=args.state, receipt_journal=args.receipt_journal,
        lifecycle_journal=args.lifecycle_journal, report_path=args.report,
        daily_report_path=args.daily_report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
