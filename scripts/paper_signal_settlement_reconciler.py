#!/usr/bin/env python3
"""Append official settlement outcomes to the paper-signal ledger."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from analysis.paper_signal_ledger import (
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


_SLUG_DATE_RE = re.compile(r"-on-([a-z]+)-(\d{1,2})-(\d{4})$")
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "live_flags_changed": False,
    "risk_limits_changed": False,
}


def market_date_from_slug(slug: str) -> str | None:
    match = _SLUG_DATE_RE.search(str(slug).lower())
    if not match:
        return None
    try:
        return datetime.strptime(
            "-".join(match.groups()), "%B-%d-%Y"
        ).date().isoformat()
    except ValueError:
        return None


def official_token_records(cache: dict[str, Any]) -> dict[str, dict[str, Any]]:
    settlements: dict[str, dict[str, Any]] = {}
    for market_id, record in cache.items():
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
            settlements[str(token_id)] = {
                "payout": payout,
                "market_id": str(market_id),
                "market_date": market_date_from_slug(str(market_id)),
                "closed_time": record.get("closed_time"),
            }
    return settlements


def official_token_settlements(cache: dict[str, Any]) -> dict[str, float]:
    """Compatibility view used by existing callers and tests."""

    return {
        token_id: float(record["payout"])
        for token_id, record in official_token_records(cache).items()
    }


def settlement_match_reasons(
    census: dict[str, Any],
    settlement: dict[str, Any],
) -> list[str]:
    reasons: list[str] = []
    census_market = str(census.get("market_id") or "")
    settled_market = str(settlement.get("market_id") or "")
    if census_market and settled_market and census_market != settled_market:
        reasons.append("token_market_id_mismatch")
    census_date = str(census.get("local_date") or census.get("market_date") or "")
    settled_date = str(settlement.get("market_date") or "")
    if census_date and settled_date and census_date != settled_date:
        reasons.append("token_market_date_mismatch")
    return reasons


def reconcile(
    *,
    ledger_path: Path,
    settlement_cache_path: Path,
    report_path: Path,
    accounting_report_path: Path | None = None,
) -> dict[str, Any]:
    ledger = PaperSignalLedger(ledger_path)
    cache = json.loads(settlement_cache_path.read_text(encoding="utf-8"))
    settlement_records = official_token_records(cache)
    settlements = {
        token_id: float(record["payout"])
        for token_id, record in settlement_records.items()
    }
    census_by_signal: dict[str, dict[str, Any]] = {}
    census_tokens: set[str] = set()
    census_market_ids: set[str] = set()
    census_dates: set[str] = set()
    cheap_signal_ids: set[str] = set()
    cheap_tokens: set[str] = set()
    cheap_exact_token_match_signals = 0
    cheap_eligible_signal_ids: set[str] = set()
    cohort_counts: Counter[str] = Counter()
    match_rejections: Counter[str] = Counter()
    exact_token_match_signals = 0
    for row in ledger.iter_events():
        signal_id = str(row.get("signal_id") or "")
        if row.get("event_type") != "census":
            continue
        token_id = str(row.get("token_id") or "")
        if token_id:
            census_tokens.add(token_id)
        try:
            displayed_ask = float(row.get("best_ask"))
        except (TypeError, ValueError):
            displayed_ask = None
        cheap_signal = (
            displayed_ask is not None and 0.0 < displayed_ask < 0.005
        )
        if cheap_signal:
            cheap_signal_ids.add(signal_id)
            if token_id:
                cheap_tokens.add(token_id)
        market_id = str(row.get("market_id") or "")
        if market_id:
            census_market_ids.add(market_id)
        local_date = str(row.get("local_date") or row.get("market_date") or "")
        if local_date:
            census_dates.add(local_date)
        cohort_counts[str(row.get("cohort_id") or "unclassified")] += 1
        settlement = settlement_records.get(token_id)
        if settlement is None:
            continue
        exact_token_match_signals += 1
        if cheap_signal:
            cheap_exact_token_match_signals += 1
        reasons = settlement_match_reasons(row, settlement)
        if reasons:
            match_rejections.update(reasons)
        else:
            census_by_signal[signal_id] = row
            if cheap_signal:
                cheap_eligible_signal_ids.add(signal_id)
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
    report = conservation_report(
        ledger.iter_events(),
        include_unique_trades=True,
    )
    accounting_report: dict[str, Any] = {}
    if accounting_report_path is not None and accounting_report_path.exists():
        loaded = json.loads(accounting_report_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            accounting_report = loaded
    source_completeness = accounting_report.get("source_completeness") or {}
    if source_completeness.get("verified") is True:
        report["financial_claims_blockers"] = [
            blocker
            for blocker in report.get("financial_claims_blockers", [])
            if blocker != "source_completeness_manifest_not_verified"
        ]
    report.update(
        {
            "settlement_cache": str(settlement_cache_path),
            "official_token_settlements": len(settlements),
            "official_settlement_markets": len(
                {
                    str(record.get("market_id") or "")
                    for record in settlement_records.values()
                }
            ),
            "official_settlement_market_dates": sorted(
                {
                    str(record["market_date"])
                    for record in settlement_records.values()
                    if record.get("market_date")
                }
            ),
            "census_unique_tokens": len(census_tokens),
            "census_market_ids": len(census_market_ids),
            "census_market_dates": sorted(census_dates),
            "census_cohort_counts": dict(sorted(cohort_counts.items())),
            "exact_token_match_signals": exact_token_match_signals,
            "exact_token_overlap_unique": len(census_tokens & settlements.keys()),
            "eligible_settlement_signals": len(candidate_signal_ids),
            "settlement_match_rejections": dict(sorted(match_rejections.items())),
            "settlement_match_status": (
                "eligible_exact_token_market_date_matches"
                if candidate_signal_ids
                else (
                    "exact_token_matches_rejected_by_market_or_date"
                    if exact_token_match_signals
                    else "no_exact_token_overlap"
                )
            ),
            "historical_fallback_used": False,
            "settlement_readiness": {
                "status": (
                    "official_outcomes_available"
                    if candidate_signal_ids
                    else (
                        "awaiting_official_market_resolution"
                        if census_dates
                        and not census_dates.intersection(
                            {
                                str(record["market_date"])
                                for record in settlement_records.values()
                                if record.get("market_date")
                            }
                        )
                        else "no_exact_token_overlap"
                    )
                ),
                "awaiting_market_dates": sorted(
                    census_dates
                    - {
                        str(record["market_date"])
                        for record in settlement_records.values()
                        if record.get("market_date")
                    }
                ),
                "latest_official_market_date": max(
                    (
                        str(record["market_date"])
                        for record in settlement_records.values()
                        if record.get("market_date")
                    ),
                    default=None,
                ),
            },
            "sub_half_cent_research": {
                "price_rule": "0 < displayed_ask < 0.005",
                "signals": len(cheap_signal_ids),
                "unique_tokens": len(cheap_tokens),
                "exact_token_match_signals": cheap_exact_token_match_signals,
                "eligible_settlement_signals": len(
                    cheap_eligible_signal_ids
                ),
                "outcomes_pending": (
                    len(cheap_signal_ids)
                    - len(cheap_eligible_signal_ids)
                ),
                "execution_claim": False,
                "purpose": "research_outcome_at_displayed_ask_only",
            },
            "accounting_report": (
                str(accounting_report_path)
                if accounting_report_path is not None
                else None
            ),
            "source_completeness_manifest_verified": (
                source_completeness.get("verified") is True
            ),
            "settlement_updates_appended": append_result.appended,
            "settlement_update_duplicates": append_result.duplicates,
            "financial_claims_ready": False,
            "safety": SAFETY,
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
    parser.add_argument("--accounting-report", type=Path)
    args = parser.parse_args()
    report = reconcile(
        ledger_path=args.ledger,
        settlement_cache_path=args.settlement_cache,
        report_path=args.report,
        accounting_report_path=args.accounting_report,
    )
    print(
        "paper_signal_settlement_reconciler "
        f"updates={report['settlement_updates_appended']} "
        f"outcome_coverage={report['all_signals_outcome_coverage']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
