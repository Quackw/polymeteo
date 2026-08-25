#!/usr/bin/env python3
"""Run the isolated forward-only operational-source FAST/CONTROL shadow."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.operational_edge_shadow_v1 import (
    apply_control_confirmation,
    apply_lifecycle_evaluation,
    apply_official_closeout,
    build_report,
    create_fast_pair,
    evaluate_branch_book,
    new_state, seal_state,
    render_daily_report,
    validate_state,
)
from work.run_transition_natural_paper_lifecycle_v1 import fetch_exact_book
from work.run_transition_shadow_observer_v1 import (
    append_jsonl, atomic_json, discover, read_bundle, read_json,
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


def run(*, bundle_roots: Iterable[Path], card_journal: Path,
        strict_confirmation: Path, official_closeouts: Path,
        contract_path: Path, lifecycle_contract_path: Path,
        state_path: Path, receipt_journal: Path, lifecycle_journal: Path,
        report_path: Path, daily_report_path: Path,
        recorded_at_utc: str | None = None, fetcher=fetch_exact_book) -> dict[str, Any]:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    contract = read_json(contract_path)
    lifecycle_contract = read_json(lifecycle_contract_path)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    validate_state(state, contract)

    roots = list(bundle_roots)
    bundle_paths = discover(
        roots, source_mtime_after_utc=contract["activated_at_utc"],
    )
    bundles = {
        path.parent.name: read_bundle(path)
        for path in bundle_paths
    }
    receipts: list[dict[str, Any]] = []
    candidate_cards = 0
    missing_bundle_cards = 0
    boundary = _utc(contract.get("activated_at_utc"))
    if boundary is None:
        raise ValueError("invalid operational-edge activation boundary")
    for card in _journal(card_journal):
        card_id = str(card.get("canary_card_id") or "")
        if not card_id or card_id in set(state.get("processed_card_ids") or []):
            continue
        book_clock = (
            (((card.get("stages") or {}).get("book") or {}).get("evidence") or {})
            .get("captured_at_utc")
        )
        parsed_book_clock = _utc(book_clock)
        if parsed_book_clock is None or parsed_book_clock <= boundary:
            continue
        candidate_cards += 1
        bundle = bundles.get(str(card.get("source_request_id") or ""))
        if bundle is None:
            missing_bundle_cards += 1
            continue
        state, receipt = create_fast_pair(card, bundle, state, contract, recorded_at_utc=now)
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
            "configured_roots": [str(path) for path in roots],
            "all_roots_exist": bool(roots) and all(path.is_dir() for path in roots),
            "discovered_post_boundary_bundles": len(bundle_paths),
            "post_boundary_candidate_cards": candidate_cards,
            "candidate_cards_missing_bundle": missing_bundle_cards,
            "status": "PROVEN" if (
                roots and all(path.is_dir() for path in roots)
                and missing_bundle_cards == 0
            ) else "BROKEN",
        },
    })
    atomic_json(report_path, report)
    daily_report_path.parent.mkdir(parents=True, exist_ok=True)
    daily_report_path.write_text(render_daily_report(report), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, action="append", required=True)
    parser.add_argument("--card-journal", type=Path, required=True)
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
        bundle_roots=args.bundle_root, card_journal=args.card_journal,
        strict_confirmation=args.strict_confirmation,
        official_closeouts=args.official_closeouts, contract_path=args.contract,
        lifecycle_contract_path=args.lifecycle_contract, state_path=args.state,
        receipt_journal=args.receipt_journal, lifecycle_journal=args.lifecycle_journal,
        report_path=args.report, daily_report_path=args.daily_report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
