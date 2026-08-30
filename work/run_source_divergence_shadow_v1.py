#!/usr/bin/env python3
"""Run isolated source-divergence observation and market-reaction shadow."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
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
    advance_event, authoritative_value, build_report, comparison_semantics,
    fast_source_identity, fast_value, independent_case_key, instant, mapping,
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
    if not markets:
        return []

    # Every divergence checkpoint needs three independent exact-token books.
    # Fetching them serially made one shadow-only checkpoint consume up to
    # three network timeouts and allowed the one-minute timer to remain busy
    # into later causal cycles.  executor.map preserves the canonical market
    # order, and any failed fetch still raises so the caller remains
    # fail-closed exactly as before.
    def fetch_market(market: Mapping[str, Any]) -> dict[str, Any]:
        raw = book_fetcher(str(market["yes_token_id"]))
        return normalize_book(raw, market, captured_at_utc=now)

    with ThreadPoolExecutor(max_workers=min(3, len(markets))) as pool:
        return list(pool.map(fetch_market, markets))


def compact_terminal_events(
    state: dict[str, Any], archive_dir: Path,
) -> dict[str, int]:
    """Archive complete terminal evidence and bound the hot state projection.

    Downstream source-lead consumers require the immutable FAST_OPEN books and
    the event-level outcome fields, but not every later polling book.  The full
    event remains recoverable as a deterministic gzip member whose canonical
    payload hash is recorded in the hot projection.  Existing archives must
    match exactly or the writer fails closed.
    """

    archive_dir.mkdir(parents=True, exist_ok=True)
    archived = already_compact = 0
    bytes_removed = 0
    events = state.get("events") if isinstance(state.get("events"), dict) else {}
    for event_id, event in list(events.items()):
        if not isinstance(event, dict):
            continue
        terminal = bool(
            event.get("status") == "SOURCE_DIVERGENCE_REJECTED"
            or (
                event.get("status") == "SOURCE_DIVERGENCE_CONFIRMED"
                and event.get("post_confirmation_complete") is True
            )
        )
        if not terminal:
            continue
        if isinstance(event.get("terminal_event_archive"), dict):
            already_compact += 1
            continue
        snapshots = event.get("snapshots") if isinstance(event.get("snapshots"), list) else []
        if not snapshots:
            raise ValueError("TERMINAL_EVENT_FAST_OPEN_SNAPSHOT_MISSING")
        canonical = (
            json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            .encode("utf-8") + b"\n"
        )
        payload_sha = hashlib.sha256(canonical).hexdigest()
        target = archive_dir / f"{event_id}.json.gz"
        if target.exists():
            with gzip.open(target, "rb") as handle:
                if hashlib.sha256(handle.read()).hexdigest() != payload_sha:
                    raise ValueError("TERMINAL_EVENT_ARCHIVE_HASH_MISMATCH")
        else:
            incoming = target.with_name(target.name + ".incoming")
            with incoming.open("wb") as raw:
                with gzip.GzipFile(
                    filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0,
                ) as compressed:
                    compressed.write(canonical)
                raw.flush()
                os.fsync(raw.fileno())
            os.replace(incoming, target)
        compact = dict(event)
        compact["snapshots"] = [snapshots[0]]
        compact["terminal_event_archive"] = {
            "schema_version": "source_divergence_terminal_event_archive_v1",
            "path": str(target),
            "payload_sha256": payload_sha,
            "archived_snapshot_count": len(snapshots),
            "retained_snapshot_count": 1,
            "complete": True,
        }
        compact_bytes = len(json.dumps(
            compact, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8"))
        bytes_removed += max(0, len(canonical) - 1 - compact_bytes)
        events[event_id] = compact
        archived += 1
    return {
        "archived_terminal_events": archived,
        "already_compact_terminal_events": already_compact,
        "hot_state_bytes_removed": bytes_removed,
    }


def run(*, wu_current_path: Path, authority_audit_path: Path, source_contract_path: Path,
        contract_path: Path, state_path: Path, receipt_journal: Path,
        lifecycle_journal: Path, report_path: Path, daily_report_path: Path,
        archive_dir: Path | None = None,
        recorded_at_utc: str | None = None, event_fetcher=fetch_event,
        book_fetcher=fetch_exact_book) -> dict[str, Any]:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    now_dt = datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(timezone.utc)
    contract = read_json(contract_path)
    boundary = validate_contract(contract)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    validate_state(state, contract)
    state.setdefault("case_index", {})
    for event_id, row in mapping(state.get("events")).items():
        key = str(row.get("independent_case_key") or "")
        if not key:
            identity = mapping(row.get("market_identity"))
            key = independent_case_key(
                str(row.get("station") or ""), str(row.get("local_date") or ""),
                str(identity.get("event_slug") or ""),
            )
            row["independent_case_key"] = key
            row["proof_eligible"] = False
            row["evidence_scope"] = "PRE_GAP_IDENTITY_DIAGNOSTIC"
        if key and row.get("proof_eligible") is True:
            state["case_index"].setdefault(key, event_id)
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
        fast_identity_status, fast_identity_reason, fast_identity_evidence = fast_source_identity(
            fast, station=station, local_date=local_date,
            unit=str(authority.get("market_unit") or "").upper(),
        )
        semantic_status, semantic_reason, semantic_evidence = comparison_semantics(
            fast, authority, source_contract,
        )
        fast_max, auth_max = fast_value(fast), authoritative_value(authority)
        first_seen = str(fast.get("effective_local_day_max_first_seen_utc") or fast.get("observed_at_utc") or "")
        observation_key = f"{station}|{local_date}|{fast_max}|{first_seen}"
        case_key = independent_case_key(station, local_date, slug)
        raw_evidence = {
            "fast_identity": fast_identity_evidence,
            "comparison_semantics": semantic_evidence,
            "fast_value": fast_max, "authoritative_value": auth_max,
            "event_slug": slug,
        }
        if not fast or not first_seen:
            continue
        first_dt = instant(first_seen)
        if first_dt is None:
            identity_status = fast_identity_status = "FAST_SOURCE_IDENTITY_UNPROVEN"
            identity_reason = fast_identity_reason = "fast_first_seen_clock_unproven"
            first_dt = now_dt
        if first_dt <= boundary or observation_key in set(state.get("processed_observation_keys") or []):
            continue
        existing_event_id = str(mapping(state.get("case_index")).get(case_key) or "")
        if existing_event_id:
            existing = state["events"][existing_event_id]
            existing.setdefault("fast_updates", []).append({
                "observation_key": observation_key, "recorded_at_utc": now,
                "raw_evidence": raw_evidence, "proof_case_created": False,
            })
            receipts.append({
                "schema_version": "source_divergence_shadow_receipt_v1",
                "observation_key": observation_key, "event_id": existing_event_id,
                "independent_case_key": case_key, "status": "OBSERVATION_ONLY",
                "reason_code": "REPEATED_FAST_UPDATE_SAME_INDEPENDENT_CASE",
                "raw_evidence": raw_evidence, "trading_mutations": 0,
            })
            state.setdefault("processed_observation_keys", []).append(observation_key)
            continue
        if (
            identity_status != "PROVEN" or fast_identity_status != "PROVEN"
            or semantic_status != "PROVEN" or fast_max is None or auth_max is None
            or fast_max <= auth_max
        ):
            reason_code = (
                fast_identity_status if fast_identity_status != "PROVEN" else
                semantic_status if semantic_status != "PROVEN" else
                identity_status if identity_status != "PROVEN" else
                "NO_FAST_ABOVE_AUTHORITATIVE"
            )
            receipts.append({
                "schema_version": "source_divergence_shadow_receipt_v1",
                "observation_key": observation_key,
                "status": "OBSERVATION_ONLY",
                "reason_code": reason_code,
                "diagnostic": fast_identity_reason if fast_identity_status != "PROVEN" else
                semantic_reason if semantic_status != "PROVEN" else identity_reason,
                "raw_evidence": raw_evidence,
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
            state.setdefault("case_index", {})[case_key] = divergence["event_id"]
            status, reason = "SOURCE_DIVERGENCE_OPEN", "FAST_ABOVE_AUTHORITATIVE_ATOMIC_BOOK_PROVEN"
            event_id = divergence["event_id"]
        except Exception as exc:
            status, reason, event_id = "NEEDS_EVIDENCE", f"{type(exc).__name__}:{exc}", None
        receipts.append({
            "schema_version": "source_divergence_shadow_receipt_v1",
            "observation_key": observation_key, "event_id": event_id,
            "independent_case_key": case_key,
            "status": status, "reason_code": reason, "trading_mutations": 0,
            "raw_evidence": raw_evidence,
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

    compaction = (
        compact_terminal_events(state, archive_dir)
        if archive_dir is not None else {
            "archived_terminal_events": 0,
            "already_compact_terminal_events": 0,
            "hot_state_bytes_removed": 0,
        }
    )
    state = seal_state(state)
    validate_state(state, contract)
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, receipts)
    append_jsonl(lifecycle_journal, lifecycle)
    report = build_report(state, generated_at_utc=now)
    report["new_receipts"] = len(receipts)
    report["new_lifecycle_rows"] = len(lifecycle)
    report["terminal_event_compaction"] = {
        "schema_version": "source_divergence_terminal_event_compaction_v1",
        **compaction,
        "full_evidence_retained": True,
        "consumer_projection_retains_fast_open": True,
        "trading_mutations": 0,
    }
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
    parser.add_argument("--archive-dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(
        wu_current_path=args.wu_current, authority_audit_path=args.authority_audit,
        source_contract_path=args.source_contract, contract_path=args.contract,
        state_path=args.state, receipt_journal=args.receipt_journal,
        lifecycle_journal=args.lifecycle_journal, report_path=args.report,
        daily_report_path=args.daily_report, archive_dir=args.archive_dir,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
