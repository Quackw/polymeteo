from __future__ import annotations

import json

from analysis.paper_signal_ledger import (
    PaperSignalLedger,
    allocation_event,
    census_event,
    execution_event,
)
from scripts.paper_signal_settlement_reconciler import reconcile


def test_reconciler_appends_only_official_outcomes_and_is_idempotent(tmp_path):
    census = census_event(
        {
            "layer": 4,
            "generator": "degree_transition",
            "source_event_id": "book:1",
            "emitted_at_utc": "2026-07-24T10:00:00Z",
            "source_cutoff_utc": "2026-07-24T09:59:59Z",
            "icao": "UUWW",
            "local_date": "2026-07-24",
            "market_id": "moscow",
            "token_id": "yes22",
            "strategy": "next_degree",
            "side": "YES",
            "bucket_low": 21.5,
            "bucket_high": 22.5,
            "unit": "C",
        }
    )
    execution = execution_event(
        census["signal_id"],
        status="executable",
        entry_price=0.25,
        all_signals_entry_price=0.25,
        fee_usd=0.01,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=0,
        reasons=("observation_only",),
        portfolio_snapshot_id="p1",
    )
    ledger_path = tmp_path / "ledger.jsonl"
    PaperSignalLedger(ledger_path).append([census, execution, allocation])
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text(
        json.dumps(
            {
                "moscow": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-24T23:00:00Z",
                    "token_settlements": {"yes22": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    first = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=report_path,
    )
    second = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=report_path,
    )

    assert first["settlement_updates_appended"] == 1
    assert first["settlement_match_status"] == (
        "eligible_exact_token_market_date_matches"
    )
    assert first["exact_token_overlap_unique"] == 1
    assert first["eligible_settlement_signals"] == 1
    assert first["historical_fallback_used"] is False
    assert first["all_signals_closed_scored"] == 1
    assert first["executable_closed_scored"] == 1
    assert first["executable_normalized_one_usd_pnl"] == 2.99
    assert first["safety"]["orders_sent"] is False
    assert first["safety"]["telegram_sent"] is False
    assert second["settlement_updates_appended"] == 0


def test_open_resolution_is_not_used(tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    ledger_path.write_text("", encoding="utf-8")
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text(
        json.dumps(
            {
                "open": {
                    "resolution_status": "resolved",
                    "token_settlements": {"yes22": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    report = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=tmp_path / "report.json",
    )
    assert report["official_token_settlements"] == 0
    assert report["settlement_match_status"] == "no_exact_token_overlap"


def test_exact_token_with_wrong_market_and_date_is_not_closed(tmp_path):
    census = census_event(
        {
            "layer": 4,
            "generator": "degree_transition",
            "cohort_id": "prospective:2026-07-24",
            "source_event_id": "book:2",
            "emitted_at_utc": "2026-07-24T10:00:00Z",
            "source_cutoff_utc": "2026-07-24T09:59:59Z",
            "icao": "UUWW",
            "local_date": "2026-07-24",
            "market_id": "highest-temperature-in-moscow-on-july-24-2026",
            "token_id": "same-token",
            "strategy": "next_degree",
            "side": "YES",
            "bucket_low": 21.5,
            "bucket_high": 22.5,
            "unit": "C",
        }
    )
    execution = execution_event(
        census["signal_id"],
        status="executable",
        entry_price=0.25,
        all_signals_entry_price=0.25,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=0,
        reasons=("observation_only",),
        portfolio_snapshot_id="p1",
        cohort_id="prospective:2026-07-24",
    )
    ledger_path = tmp_path / "ledger.jsonl"
    PaperSignalLedger(ledger_path).append([census, execution, allocation])
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text(
        json.dumps(
            {
                "highest-temperature-in-paris-on-july-23-2026": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-23T23:00:00Z",
                    "token_settlements": {"same-token": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    report = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=tmp_path / "report.json",
    )
    assert report["settlement_updates_appended"] == 0
    assert report["exact_token_match_signals"] == 1
    assert report["eligible_settlement_signals"] == 0
    assert report["settlement_match_status"] == (
        "exact_token_matches_rejected_by_market_or_date"
    )
    assert report["settlement_match_rejections"] == {
        "token_market_date_mismatch": 1,
        "token_market_id_mismatch": 1,
    }
    assert report["execution_status_counts"] == {"executable": 1}


def test_future_prospective_cohort_stays_open_without_token_overlap(tmp_path):
    census = census_event(
        {
            "layer": 4,
            "generator": "degree_transition",
            "cohort_id": "degree_transition_prefilter:v2:2026-07-25",
            "source_event_id": "book:future",
            "emitted_at_utc": "2026-07-25T10:00:00Z",
            "source_cutoff_utc": "2026-07-25T09:59:59Z",
            "icao": "KATL",
            "local_date": "2026-07-25",
            "market_id": "highest-temperature-in-atlanta-on-july-25-2026",
            "token_id": "future-token",
            "strategy": "next_degree",
            "side": "YES",
            "bucket_low": 79.5,
            "bucket_high": 81.5,
            "unit": "F",
        }
    )
    execution = execution_event(
        census["signal_id"],
        status="executable",
        entry_price=0.25,
        all_signals_entry_price=0.25,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=0,
        reasons=("observation_only",),
        portfolio_snapshot_id="p1",
        cohort_id="degree_transition_prefilter:v2:2026-07-25",
    )
    ledger_path = tmp_path / "ledger.jsonl"
    PaperSignalLedger(ledger_path).append([census, execution, allocation])
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text(
        json.dumps(
            {
                "highest-temperature-in-atlanta-on-july-24-2026": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-24T23:00:00Z",
                    "token_settlements": {"old-token": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    report = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=tmp_path / "report.json",
    )
    assert report["settlement_updates_appended"] == 0
    assert report["settlement_match_status"] == "no_exact_token_overlap"
    assert report["census_market_dates"] == ["2026-07-25"]
    assert report["official_settlement_market_dates"] == ["2026-07-24"]
    assert report["census_cohort_counts"] == {
        "degree_transition_prefilter:v2:2026-07-25": 1
    }
    assert report["all_signals_unscored_or_open"] == 1
    assert report["settlement_readiness"] == {
        "status": "awaiting_official_market_resolution",
        "awaiting_market_dates": ["2026-07-25"],
        "latest_official_market_date": "2026-07-24",
    }


def test_rejected_sub_half_cent_signal_still_gets_research_outcome(tmp_path):
    census = census_event(
        {
            "layer": 4,
            "generator": "degree_transition",
            "cohort_id": "degree_transition_prefilter:v2:2026-07-24",
            "source_event_id": "book:cheap",
            "emitted_at_utc": "2026-07-24T10:00:00Z",
            "source_cutoff_utc": "2026-07-24T09:59:59Z",
            "icao": "KSEA",
            "local_date": "2026-07-24",
            "market_id": "highest-temperature-in-seattle-on-july-24-2026",
            "token_id": "cheap-yes",
            "strategy": "degree_transition_candidate",
            "side": "YES",
            "bucket_low": 75.0,
            "bucket_high": 77.0,
            "unit": "F",
            "best_ask": 0.001,
        }
    )
    execution = execution_event(
        census["signal_id"],
        status="rejected",
        reasons=("ask_below_reliable_entry_floor",),
        all_signals_entry_price=0.001,
        all_signals_fee_usd=0.05,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=0,
        reasons=("not_executable_at_one_usd",),
        portfolio_snapshot_id="p1",
        cohort_id="degree_transition_prefilter:v2:2026-07-24",
    )
    ledger_path = tmp_path / "ledger.jsonl"
    PaperSignalLedger(ledger_path).append([census, execution, allocation])
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text(
        json.dumps(
            {
                "highest-temperature-in-seattle-on-july-24-2026": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-24T23:00:00Z",
                    "token_settlements": {"cheap-yes": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    report = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=tmp_path / "report.json",
    )
    assert report["all_signals_closed_scored"] == 1
    assert report["executable_closed_scored"] == 0
    assert report["all_signals_normalized_one_usd_pnl"] == 998.95
    assert report["sub_half_cent_research"] == {
        "price_rule": "0 < displayed_ask < 0.005",
        "signals": 1,
        "unique_tokens": 1,
        "exact_token_match_signals": 1,
        "eligible_settlement_signals": 1,
        "outcomes_pending": 0,
        "execution_claim": False,
        "purpose": "research_outcome_at_displayed_ask_only",
    }


def test_verified_accounting_manifest_is_preserved_in_settlement_report(tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    ledger_path.write_text("", encoding="utf-8")
    cache_path = tmp_path / "settlements.json"
    cache_path.write_text("{}", encoding="utf-8")
    accounting_report = tmp_path / "accounting.json"
    accounting_report.write_text(
        json.dumps({"source_completeness": {"verified": True}}),
        encoding="utf-8",
    )

    report = reconcile(
        ledger_path=ledger_path,
        settlement_cache_path=cache_path,
        report_path=tmp_path / "report.json",
        accounting_report_path=accounting_report,
    )

    assert report["source_completeness_manifest_verified"] is True
    assert "source_completeness_manifest_not_verified" not in (
        report["financial_claims_blockers"]
    )
