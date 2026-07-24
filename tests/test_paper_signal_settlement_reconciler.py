from __future__ import annotations

import json

from core.paper_signal_ledger import (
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
    assert first["all_signals_closed_scored"] == 1
    assert first["executable_closed_scored"] == 1
    assert first["executable_normalized_one_usd_pnl"] == 2.99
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
