#!/usr/bin/env python3
"""Run isolated SOURCE_LEAD_SHADOW_V1 from proven divergence events."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.source_lead_shadow_v1 import (
    apply_official_closeout, build_report, create_signal, evaluate_lifecycle,
    instant, mapping, new_state, observe_market, render_daily_report, seal,
    target_book, validate_state,
)
from work.run_transition_natural_paper_lifecycle_v1 import fetch_exact_book
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


def journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.open(encoding="utf-8"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def model_card(event: dict[str, Any], causal_cards: list[dict[str, Any]],
               cards: list[dict[str, Any]]) -> dict[str, Any] | None:
    station = str(event.get("station") or "").upper()
    local_date = str(event.get("local_date") or "")
    official = event.get("authoritative_value_at_open")
    target = float(official) + 1.0 if isinstance(official, (int, float)) else None
    book = target_book(event, target) if target is not None else {}
    token = str(book.get("token_id") or "")
    opened = instant(event.get("opened_at_utc"))
    if target is None or not token or opened is None:
        return None
    eligible = []
    for card in causal_cards:
        recorded = instant(card.get("model_recorded_at_utc"))
        decision = instant(card.get("model_decision_at_utc"))
        if (
            card.get("schema_version") == "source_lead_causal_model_card_v1"
            and str(card.get("station") or "").upper() == station
            and str(card.get("local_date") or "") == local_date
            and card.get("official_reached") == official
            and card.get("target") == target
            and str(card.get("exact_token_id") or "") == token
            and recorded is not None and recorded <= opened
            and decision is not None and decision <= opened
        ):
            eligible.append((recorded, card))
    if eligible:
        return max(eligible, key=lambda row: row[0])[1]
    eligible = []
    for card in cards:
        stages = mapping(card.get("stages"))
        reached = mapping(mapping(stages.get("reached")).get("evidence"))
        exact = mapping(mapping(stages.get("exact_next")).get("evidence"))
        value = mapping(mapping(stages.get("value")).get("evidence"))
        clock = instant(card.get("observer_recorded_at_utc"))
        value_clock = instant(value.get("captured_at_utc"))
        if (
            str(card.get("station") or "").upper() == station
            and str(card.get("market_date") or "") == local_date
            and reached.get("reached_value") == official
            and exact.get("expected_next_value") == target
            and str(exact.get("token_id") or "") == token
            and clock is not None and clock <= opened
            and value_clock is not None and value_clock <= opened
        ):
            eligible.append((clock, card))
    return max(eligible, key=lambda row: row[0])[1] if eligible else None


def authoritative_preceded_fast_card(
    event: dict[str, Any], causal_cards: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return exact proof that authoritative reached FAST before FAST did.

    A divergence producer can briefly hold an older authoritative maximum than
    the atomic probability passport.  That must not be reported as a missing
    model card or as operational lead.  Only an exact event/station/date card,
    frozen no later than the FAST source clock and carrying the exact FAST+1
    token, is sufficient to invalidate the apparent lead.
    """
    station = str(event.get("station") or "").upper()
    local_date = str(event.get("local_date") or "")
    event_slug = str(mapping(event.get("market_identity")).get("event_slug") or "")
    provider = str(event.get("authoritative_provider") or "")
    fast_value = event.get("fast_value")
    fast_seen = instant(event.get("fast_first_seen_at_utc"))
    if not isinstance(fast_value, (int, float)) or fast_seen is None:
        return None
    next_book = target_book(event, float(fast_value) + 1.0)
    next_token = str(next_book.get("token_id") or "")
    if not next_token:
        return None
    eligible = []
    for card in causal_cards:
        recorded = instant(card.get("model_recorded_at_utc"))
        decision = instant(card.get("model_decision_at_utc"))
        reached = card.get("official_reached")
        if (
            card.get("schema_version") == "source_lead_causal_model_card_v1"
            and str(card.get("station") or "").upper() == station
            and str(card.get("local_date") or "") == local_date
            and str(card.get("event_slug") or "") == event_slug
            and str(card.get("official_provider") or "") == provider
            and isinstance(reached, (int, float)) and float(reached) >= float(fast_value)
            and card.get("target") == float(fast_value) + 1.0
            and str(card.get("exact_token_id") or "") == next_token
            and recorded is not None and recorded <= fast_seen
            and decision is not None and decision <= fast_seen
        ):
            eligible.append((recorded, card))
    return max(eligible, key=lambda row: row[0])[1] if eligible else None


def contains_token(value: Any, token: str) -> bool:
    if isinstance(value, dict):
        if str(value.get("token_id") or value.get("exact_token_id") or "") == token:
            return True
        return any(contains_token(row, token) for row in value.values())
    if isinstance(value, list):
        return any(contains_token(row, token) for row in value)
    return False


def passports(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    payload = read_json(path) if path.exists() else {}
    rows = payload.get("passports") or {}
    return {
        (str(row.get("station") or "").upper(), str(row.get("market_date") or "")): row
        for row in rows.values() if isinstance(row, dict)
    } if isinstance(rows, dict) else {}


def fetch_signal_books(
    signals: list[tuple[str, dict[str, Any]]],
    fetcher,
    *,
    max_workers: int = 6,
) -> dict[str, tuple[Mapping[str, Any] | None, Exception | None]]:
    """Fetch independent exact-token lifecycle books with bounded concurrency.

    Results remain keyed by the pre-existing signal identity.  A failed fetch
    is returned as evidence for the existing fail-closed lifecycle receipt;
    it never falls back to another token or a later shared book.
    """

    if not signals:
        return {}

    def fetch_one(item: tuple[str, dict[str, Any]]):
        signal_id, signal = item
        try:
            return signal_id, fetcher(str(signal.get("exact_token_id") or "")), None
        except Exception as exc:  # preserved and recorded by the caller
            return signal_id, None, exc

    workers = max(1, min(int(max_workers), len(signals)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(fetch_one, signals))
    return {signal_id: (book, error) for signal_id, book, error in rows}


def causal_book_clock(book: Mapping[str, Any]) -> str:
    """Return the exact receive clock frozen with this fetched book.

    The run-level clock is captured before the concurrent network requests and
    therefore cannot be used to evaluate their later causal snapshots.  Do not
    add a grace period here: a missing or malformed per-book clock must still
    fail closed in ``evaluate_book``.
    """

    value = book.get("captured_at_utc")
    return str(value) if instant(value) is not None else ""


def run(*, divergence_state: Path, card_journal: Path, model_card_state: Path,
        normal_state: Path,
        official_closeouts: Path, contract_path: Path, lifecycle_contract_path: Path,
        state_path: Path, receipt_journal: Path, lifecycle_journal: Path,
        report_path: Path, daily_report_path: Path, recorded_at_utc: str | None = None,
        fetcher=fetch_exact_book) -> dict[str, Any]:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    now_dt = instant(now)
    contract = read_json(contract_path)
    lifecycle_contract = read_json(lifecycle_contract_path)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    validate_state(state, contract)
    divergence = read_json(divergence_state) if divergence_state.exists() else {}
    cards = journal(card_journal)
    model_state = read_json(model_card_state) if model_card_state.exists() else {}
    causal_cards = [row for row in (model_state.get("cards") or {}).values() if isinstance(row, dict)]
    normal = read_json(normal_state) if normal_state.exists() else {}
    grace = float(contract.get("model_card_delivery_grace_seconds") or 0)
    receipts: list[dict[str, Any]] = []
    lifecycle: list[dict[str, Any]] = []
    proof_events = pending_cards = 0
    events = divergence.get("events") if isinstance(divergence.get("events"), dict) else {}
    for event in events.values():
        if not isinstance(event, dict) or event.get("proof_eligible") is not True:
            continue
        opened = instant(event.get("opened_at_utc"))
        if opened is None or opened <= instant(contract.get("activated_at_utc")):
            continue
        proof_events += 1
        event_id = str(event.get("event_id") or "")
        if event_id in set(state.get("processed_divergence_event_ids") or []):
            continue
        card = model_card(event, causal_cards, cards)
        preceded = authoritative_preceded_fast_card(event, causal_cards) if card is None else None
        if preceded is not None:
            receipt = {
                "schema_version": "source_lead_shadow_receipt_v1",
                "source_divergence_event_id": event_id,
                "status": "OBSERVATION_ONLY",
                "reason_code": "AUTHORITATIVE_REACHED_FAST_VALUE_BEFORE_FAST",
                "signal_id": None,
                "authoritative_card_id": preceded.get("card_id"),
                "authoritative_reached": preceded.get("official_reached"),
                "authoritative_decision_at_utc": preceded.get("model_decision_at_utc"),
                "fast_first_seen_at_utc": event.get("fast_first_seen_at_utc"),
                "trading_mutations": 0,
            }
            state["processed_divergence_event_ids"].append(event_id)
            state["receipts"].append(receipt)
            state = seal(state)
            receipts.append(receipt)
            continue
        if card is None and now_dt is not None and (now_dt - opened).total_seconds() <= grace:
            pending_cards += 1
            continue
        official = event.get("authoritative_value_at_open")
        target = float(official) + 1.0 if isinstance(official, (int, float)) else -999.0
        token = str(target_book(event, target).get("token_id") or "")
        state, receipt = create_signal(
            event, card, state, contract, recorded_at_utc=now,
            normal_overlap=bool(token and contains_token(normal, token)),
        )
        receipts.append(receipt)

    current_events = {
        str(row.get("event_id") or ""): row for row in events.values() if isinstance(row, dict)
    }
    closeouts = passports(official_closeouts)
    signal_rows = [
        (str(signal_id), signal)
        for signal_id, signal in list((state.get("signals") or {}).items())
        if isinstance(signal, dict)
    ]
    fetched_books = fetch_signal_books(signal_rows, fetcher)
    for signal_id, signal in signal_rows:
        event = mapping(current_events.get(str(signal.get("event_id") or "")))
        book, fetch_error = fetched_books.get(signal_id, (None, RuntimeError(
            "EXACT_TOKEN_BOOK_FETCH_RESULT_MISSING"
        )))
        if fetch_error is None and isinstance(book, Mapping):
            try:
                book_clock = causal_book_clock(book)
                signal = observe_market(
                    signal, book, contract, observed_at_utc=book_clock,
                    authoritative_confirmed_at_utc=event.get("authoritative_confirmed_at_utc"),
                    fast_lead_seconds=event.get("fast_lead_seconds"),
                )
                signal, evaluation = evaluate_lifecycle(
                    signal, book, lifecycle_contract, observed_at_utc=book_clock,
                )
                lifecycle.append({
                    "schema_version": "source_lead_shadow_lifecycle_v1",
                    "signal_id": signal_id, "recorded_at_utc": book_clock,
                    "evaluation": evaluation, "trading_mutations": 0,
                })
            except Exception as exc:
                fetch_error = exc
        if fetch_error is not None or not isinstance(book, Mapping):
            exc = fetch_error or RuntimeError("EXACT_TOKEN_BOOK_FETCH_RESULT_INVALID")
            lifecycle.append({
                "schema_version": "source_lead_shadow_lifecycle_v1",
                "signal_id": signal_id, "recorded_at_utc": now,
                "status": "NEEDS_EVIDENCE", "reason_code": "EXACT_TOKEN_BOOK_FETCH_FAILED",
                "diagnostic": f"{type(exc).__name__}:{exc}", "trading_mutations": 0,
            })
        passport = closeouts.get((str(signal.get("station") or "").upper(), str(signal.get("local_date") or "")))
        if passport:
            signal = apply_official_closeout(signal, passport)
        state["signals"][signal_id] = signal

    state = seal(state)
    validate_state(state, contract)
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, receipts)
    append_jsonl(lifecycle_journal, lifecycle)
    report = build_report(state, contract, generated_at_utc=now)
    report["input_coverage"] = {
        "status": "PROVEN" if divergence.get("schema_version") == "source_divergence_shadow_state_v1" and card_journal.exists() and model_card_state.exists() else "BROKEN",
        "divergence_state_present": divergence_state.exists(), "card_journal_present": card_journal.exists(),
        "causal_model_state_present": model_card_state.exists(),
        "causal_model_state_schema": model_state.get("schema_version"),
        "causal_model_cards": len(causal_cards),
        "normal_state_present": normal_state.exists(), "proof_divergence_events": proof_events,
        "pending_causal_full_cards": pending_cards,
        "available_leading_providers": sorted({
            str(mapping(mapping(row).get("source_identity")).get("fast", {}).get("provider") or "")
            for row in events.values() if isinstance(row, dict)
        } - {""}),
    }
    report["new_receipts"] = len(receipts)
    report["new_lifecycle_rows"] = len(lifecycle)
    atomic_json(report_path, report)
    daily_report_path.parent.mkdir(parents=True, exist_ok=True)
    daily_report_path.write_text(render_daily_report(report), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("divergence-state", "card-journal", "model-card-state", "normal-state", "official-closeouts", "contract", "lifecycle-contract", "state", "receipt-journal", "lifecycle-journal", "report", "daily-report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        divergence_state=args.divergence_state, card_journal=args.card_journal,
        model_card_state=args.model_card_state,
        normal_state=args.normal_state, official_closeouts=args.official_closeouts,
        contract_path=args.contract, lifecycle_contract_path=args.lifecycle_contract,
        state_path=args.state, receipt_journal=args.receipt_journal,
        lifecycle_journal=args.lifecycle_journal, report_path=args.report,
        daily_report_path=args.daily_report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
