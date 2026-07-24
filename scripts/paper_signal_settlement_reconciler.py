#!/usr/bin/env python3
"""Append official settlement outcomes to the paper-signal ledger."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from core.paper_signal_ledger import (
        PaperSignalLedger,
        conservation_report,
        execution_event,
    )
except ModuleNotFoundError:
    from paper_signal_ledger import (  # type: ignore[no-redef]
        PaperSignalLedger,
        conservation_report,
        execution_event,
    )


def official_token_settlements(cache: dict[str, Any]) -> dict[str, float]:
    settlements: dict[str, float] = {}
    for record in cache.values():
        if not isinstance(record, dict) or record.get("resolution_status") != "resolved":
            continue
        explicit_final = (
            record.get("official_result_confirmed") is True
            and record.get("local_day_finished") is True
        )
        if not explicit_final and not record.get("closed_time"):
            continue
        for token_id, value in (record.get("token_settlements") or {}).items():
            payout = float(value)
            if payout not in (0.0, 1.0):
                continue
            settlements[str(token_id)] = payout
    return settlements


def reconcile(
    *,
    ledger_path: Path,
    settlement_cache_path: Path,
    report_path: Path,
) -> dict[str, Any]:
    ledger = PaperSignalLedger(ledger_path)
    cache = json.loads(settlement_cache_path.read_text(encoding="utf-8"))
    settlements = official_token_settlements(cache)
    census_by_signal: dict[str, dict[str, Any]] = {}
    for row in ledger.iter_events():
        signal_id = str(row.get("signal_id") or "")
        if (
            row.get("event_type") == "census"
            and str(row.get("token_id") or "") in settlements
        ):
            census_by_signal[signal_id] = row
    candidate_signal_ids = set(census_by_signal)
    execution_by_signal: dict[str, dict[str, Any]] = {}
    for row in ledger.iter_events():
        signal_id = str(row.get("signal_id") or "")
        if (
            row.get("event_type") == "execution"
            and signal_id in candidate_signal_ids
        ):
            execution_by_signal[signal_id] = row

    updates: list[dict[str, Any]] = []
    for signal_id, census in census_by_signal.items():
        payout = settlements.get(str(census.get("token_id") or ""))
        previous = execution_by_signal.get(signal_id)
        if payout is None or previous is None:
            continue
        if (
            previous.get("settlement_value") == payout
            and previous.get("execution_status") in {"closed", "rejected"}
        ):
            continue
        executable = previous.get("execution_status") in {"executable", "closed"}
        updates.append(
            execution_event(
                signal_id,
                status="closed" if executable else "rejected",
                reasons=previous.get("reasons") or (),
                warnings=previous.get("warnings") or (),
                entry_price=previous.get("entry_price"),
                settlement_value=payout,
                fee_usd=float(previous.get("fee_usd") or 0.0),
                quote_cutoff_utc=previous.get("quote_cutoff_utc"),
                ask_depth_usd=previous.get("ask_depth_usd"),
                all_signals_entry_price=previous.get("all_signals_entry_price"),
                all_signals_fee_usd=previous.get("all_signals_fee_usd"),
                cohort_id=previous.get("cohort_id"),
            )
        )
    append_result = ledger.append(updates)
    # Release the first ledger index before building the complete report. The
    # runtime unit is intentionally capped at 384 MiB.
    del census_by_signal, execution_by_signal, updates
    report = conservation_report(ledger.iter_events())
    report.update(
        {
            "settlement_cache": str(settlement_cache_path),
            "official_token_settlements": len(settlements),
            "settlement_updates_appended": append_result.appended,
            "settlement_update_duplicates": append_result.duplicates,
            "financial_claims_ready": False,
        }
    )
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = reconcile(
        ledger_path=args.ledger,
        settlement_cache_path=args.settlement_cache,
        report_path=args.report,
    )
    print(
        "paper_signal_settlement_reconciler "
        f"updates={report['settlement_updates_appended']} "
        f"outcome_coverage={report['all_signals_outcome_coverage']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
