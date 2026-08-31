#!/usr/bin/env python3
"""Run the isolated forward-only operational-source FAST/CONTROL shadow."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.operational_edge_shadow_v1 import (
    apply_control_confirmation,
    apply_lifecycle_evaluation,
    apply_official_closeout,
    build_report,
    create_fast_pair_from_divergence,
    evaluate_branch_book,
    new_state, seal_state,
    render_daily_report,
    validate_state,
)
from work.run_transition_natural_paper_lifecycle_v1 import fetch_exact_book
from work.run_transition_shadow_observer_v1 import (
    append_jsonl, atomic_json, read_json,
)


def _journal(path: Path) -> list[dict[str, Any]]:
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


def _utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _strict_rows(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    payload = read_json(path) if path.exists() else {}
    rows = payload.get("cities") or []
    return {
        (str(row.get("icao") or "").upper(), str(row.get("target_local_date") or "")): row
        for row in rows if isinstance(row, dict)
    }


def _passports(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    payload = read_json(path) if path.exists() else {}
    rows = payload.get("passports") or {}
    result = {}
    for row in rows.values() if isinstance(rows, dict) else []:
        if isinstance(row, dict):
            result[(str(row.get("station") or "").upper(), str(row.get("market_date") or ""))] = row
    return result


def _model_card_for_event(
    event: dict[str, Any], cards: list[dict[str, Any]],
    causal_cards: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return the latest exact model card that already existed at FAST_OPEN."""
    station = str(event.get("station") or "").upper()
    local_date = str(event.get("local_date") or "")
    reached = event.get("fast_value")
    opened = _utc(event.get("opened_at_utc"))
    snapshots = event.get("snapshots") if isinstance(event.get("snapshots"), list) else []
    first = snapshots[0] if snapshots and isinstance(snapshots[0], dict) else {}
    target = float(reached) + 1.0 if isinstance(reached, (int, float)) else None
    books = [
        row for row in first.get("books") or []
        if isinstance(row, dict) and row.get("bucket") == target
    ]
    token = str(books[0].get("token_id") or "") if len(books) == 1 else ""
    if opened is None or target is None or not token:
        return None
    eligible: list[tuple[datetime, dict[str, Any]]] = []
    for card in causal_cards:
        recorded = _utc(card.get("model_recorded_at_utc"))
        decision = _utc(card.get("model_decision_at_utc"))
        atomic = _utc(card.get("atomic_snapshot_at_utc"))
        if not (
            card.get("schema_version") == "source_lead_causal_model_card_v1"
            and str(card.get("station") or "").upper() == station
            and str(card.get("local_date") or "") == local_date
            and card.get("official_reached") == reached
            and card.get("target") == target
            and str(card.get("exact_token_id") or "") == token
            and recorded is not None and recorded <= opened
            and decision is not None and decision <= opened
            and atomic is not None and atomic <= opened
        ):
            continue
        eligible.append((recorded, card))
    if eligible:
        return max(eligible, key=lambda item: item[0])[1]
    eligible = []
    for card in cards:
        stages = card.get("stages") if isinstance(card.get("stages"), dict) else {}
        reached_evidence = ((stages.get("reached") or {}).get("evidence") or {})
        exact = ((stages.get("exact_next") or {}).get("evidence") or {})
        value = ((stages.get("value") or {}).get("evidence") or {})
        card_clock = _utc(card.get("observer_recorded_at_utc"))
        value_clock = _utc(value.get("captured_at_utc"))
        if not (
            str(card.get("station") or "").upper() == station
            and str(card.get("market_date") or "") == local_date
            and reached_evidence.get("reached_value") == reached
            and exact.get("expected_next_value") == target
            and str(exact.get("token_id") or "") == token
            and card_clock is not None and card_clock <= opened
            and value_clock is not None and value_clock <= opened
        ):
            continue
        eligible.append((card_clock, card))
    return max(eligible, key=lambda item: item[0])[1] if eligible else None


def run(*, divergence_state: Path, card_journal: Path, model_card_state: Path,
        strict_confirmation: Path, official_closeouts: Path,
        contract_path: Path, lifecycle_contract_path: Path,
        state_path: Path, receipt_journal: Path, lifecycle_journal: Path,
        report_path: Path, daily_report_path: Path,
        recorded_at_utc: str | None = None, fetcher=fetch_exact_book) -> dict[str, Any]:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    contract = read_json(contract_path)
    lifecycle_contract = read_json(lifecycle_contract_path)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    try:
        validate_state(state, contract)
    except ValueError:
        # A boundary upgrade is allowed only from the proven empty legacy shell.
        if not (
            state.get("schema_version") == "operational_edge_shadow_state_v1"
            and not (state.get("pairs") or {})
            and state.get("contract_id") != contract.get("contract_id")
        ):
            raise
        legacy = state
        state = new_state(contract)
        state["legacy_contract_id"] = legacy.get("contract_id")
        state["legacy_diagnostic_receipt_count"] = len(legacy.get("receipts") or [])
        state = seal_state(state)
        validate_state(state, contract)

    receipts: list[dict[str, Any]] = []
    boundary = _utc(contract.get("activated_at_utc"))
    if boundary is None:
        raise ValueError("invalid operational-edge activation boundary")
    now_dt = _utc(now)
    if now_dt is None:
        raise ValueError("invalid operational-edge recorded clock")
    divergence = read_json(divergence_state) if divergence_state.exists() else {}
    events = divergence.get("events") if isinstance(divergence.get("events"), dict) else {}
    cards = _journal(card_journal)
    model_state = read_json(model_card_state) if model_card_state.exists() else {}
    causal_cards = [
        row for row in (model_state.get("cards") or {}).values()
        if isinstance(row, dict)
    ] if isinstance(model_state.get("cards"), dict) else []
    proof_events = 0
    pending_model_delivery = 0
    model_matched = 0
    expired_model_missing = 0
    grace = int(contract.get("model_card_delivery_grace_seconds") or 0)
    for event in events.values():
        if not isinstance(event, dict) or event.get("proof_eligible") is not True:
            continue
        opened = _utc(event.get("opened_at_utc"))
        if opened is None or opened <= boundary:
            continue
        proof_events += 1
        event_id = str(event.get("event_id") or "")
        if event_id in set(state.get("processed_divergence_event_ids") or []):
            continue
        card = _model_card_for_event(event, cards, causal_cards)
        if card is None and (now_dt - opened).total_seconds() <= grace:
            pending_model_delivery += 1
            continue
        if card is None:
            expired_model_missing += 1
        else:
            model_matched += 1
        state, receipt = create_fast_pair_from_divergence(
            event, card, state, contract, recorded_at_utc=now,
        )
        receipts.append(receipt)

    strict = _strict_rows(strict_confirmation)
    lifecycle_rows: list[dict[str, Any]] = []
    for pair_id in sorted(state.get("pairs") or {}):
        pair = state["pairs"][pair_id]
        control_status = (pair.get("control") or {}).get("status")
        if control_status in {"WAITING_CONTROL", "WAITING_CONTROL_BOOK"}:
            strict_row = strict.get((pair["station"], pair["local_date"]))
            if strict_row:
                book = None
                strict_max = strict_row.get("source_summary_max_native")
                try:
                    if strict_row.get("source_confirmed_intraday") is True and float(strict_max) >= float(pair["reached_x"]):
                        book = fetcher(pair["exact_token_id"])
                except (TypeError, ValueError, Exception):
                    book = None
                pair = apply_control_confirmation(pair, strict_row, book, contract, recorded_at_utc=now)

        for branch_name in ("FAST", "CONTROL"):
            branch = pair.get(branch_name.lower()) or {}
            if branch.get("status") not in {"PAPER_FILLED", "OPEN"}:
                continue
            try:
                current = fetcher(pair["exact_token_id"])
                evaluation = evaluate_branch_book(
                    pair, branch_name, current, lifecycle_contract, observed_at_utc=now,
                )
            except Exception as exc:
                evaluation = {
                    "schema_version": "operational_edge_shadow_lifecycle_evaluation_v1",
                    "pair_id": pair_id, "branch": branch_name,
                    "status": "NEEDS_EVIDENCE",
                    "reason_code": "CURRENT_EXACT_TOKEN_BOOK_FETCH_FAILED",
                    "diagnostic": f"{type(exc).__name__}: {exc}",
                    "main_pnl_influence": False, "economic_action": "NONE",
                }
            lifecycle_rows.append(evaluation)
            pair = apply_lifecycle_evaluation(pair, evaluation)
        state["pairs"][pair_id] = pair

    passports = _passports(official_closeouts)
    for pair_id, pair in list((state.get("pairs") or {}).items()):
        passport = passports.get((pair["station"], pair["local_date"]))
        if passport:
            state["pairs"][pair_id] = apply_official_closeout(pair, passport)

    # Core state is integrity-protected; refresh only after all isolated projections.
    state = seal_state(state)
    validate_state(state, contract)
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, receipts)
    append_jsonl(lifecycle_journal, lifecycle_rows)
    report = build_report(state, contract, generated_at_utc=now)
    report.update({
        "new_fast_pairs": sum(row.get("status") == "PAIR_CREATED" for row in receipts),
        "new_lifecycle_evaluations": len(lifecycle_rows),
        "trading_mutations": 0,
        "input_coverage": {
            "fast_input_policy": contract.get("fast_input_policy"),
            "divergence_state_path": str(divergence_state),
            "divergence_state_present": divergence_state.is_file(),
            "card_journal_present": card_journal.is_file(),
            "causal_model_state_path": str(model_card_state),
            "causal_model_state_present": model_card_state.is_file(),
            "causal_model_state_schema": model_state.get("schema_version"),
            "causal_model_card_count": len(causal_cards),
            "proof_divergence_events": proof_events,
            "causal_model_cards_matched": model_matched,
            "pending_model_card_delivery": pending_model_delivery,
            "expired_model_card_missing": expired_model_missing,
            "legacy_canary_fast_input_disabled": True,
            "status": "PROVEN" if (
                divergence_state.is_file() and card_journal.is_file()
                and model_card_state.is_file()
                and divergence.get("schema_version") == "source_divergence_shadow_state_v1"
                and model_state.get("schema_version") == "source_lead_causal_model_state_v1"
            ) else "BROKEN",
        },
    })
    atomic_json(report_path, report)
    daily_report_path.parent.mkdir(parents=True, exist_ok=True)
    daily_report_path.write_text(render_daily_report(report), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--divergence-state", type=Path, required=True)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--model-card-state", type=Path, required=True)
    parser.add_argument("--strict-confirmation", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--lifecycle-contract", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--receipt-journal", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--daily-report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        divergence_state=args.divergence_state, card_journal=args.card_journal,
        model_card_state=args.model_card_state,
        strict_confirmation=args.strict_confirmation,
        official_closeouts=args.official_closeouts, contract_path=args.contract,
        lifecycle_contract_path=args.lifecycle_contract, state_path=args.state,
        receipt_journal=args.receipt_journal, lifecycle_journal=args.lifecycle_journal,
        report_path=args.report, daily_report_path=args.daily_report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
