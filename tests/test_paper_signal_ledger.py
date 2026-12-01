from __future__ import annotations

import pytest

from analysis.paper_signal_ledger import (
    PaperSignalLedger,
    allocation_event,
    census_event,
    conservation_report,
    execution_event,
)


def signal(*, token: str = "yes-22", emitted: str = "2026-07-24T10:01:00Z"):
    return {
        "layer": 4,
        "generator": "degree_transition",
        "source_event_id": "book:123",
        "emitted_at_utc": emitted,
        "source_cutoff_utc": "2026-07-24T10:00:59Z",
        "icao": "uuww",
        "city": "Moscow",
        "local_date": "2026-07-24",
        "market_id": "moscow-tmax",
        "token_id": token,
        "strategy": "next_degree",
        "side": "yes",
        "bucket_low": 21.5,
        "bucket_high": 22.5,
        "unit": "c",
    }


def test_three_contours_are_deterministic_idempotent_and_conserved(tmp_path):
    first = census_event(signal())
    repeated = census_event(signal())
    assert first["signal_id"] == repeated["signal_id"]
    assert first["opportunity_id"] == repeated["opportunity_id"]
    assert first["icao"] == "UUWW"
    assert first["side"] == "YES"

    closed = execution_event(
        first["signal_id"],
        status="closed",
        entry_price=0.25,
        settlement_value=1.0,
        fee_usd=0.02,
        ask_depth_usd=10,
    )
    allocated = allocation_event(
        first["signal_id"],
        allocation_usd=5,
        reasons=("iron_priority",),
        portfolio_snapshot_id="portfolio-1",
        normalized_pnl_usd=closed["normalized_pnl_usd"],
    )
    ledger = PaperSignalLedger(tmp_path / "ledger.jsonl")
    result = ledger.append([first, closed, allocated])
    assert (result.appended, result.duplicates) == (3, 0)
    again = ledger.append([repeated, closed, allocated])
    assert (again.appended, again.duplicates) == (0, 3)

    report = conservation_report(ledger.read())
    assert report["conservation_ok"] is True
    assert report["all_signals_normalized_one_usd_pnl"] == pytest.approx(2.98)
    assert report["executable_normalized_one_usd_pnl"] == pytest.approx(2.98)
    assert report["allocated_pnl"] is None
    assert report["allocated_pnl_diagnostic_unverified"] == pytest.approx(14.9)


def test_zero_allocation_classifies_missed_and_prevented(tmp_path):
    winner = census_event(signal(token="winner", emitted="2026-07-24T10:01:00Z"))
    loser = census_event(signal(token="loser", emitted="2026-07-24T10:02:00Z"))
    winner_close = execution_event(
        winner["signal_id"], status="closed", entry_price=0.5, settlement_value=1
    )
    loser_close = execution_event(
        loser["signal_id"], status="closed", entry_price=0.5, settlement_value=0
    )
    events = [
        winner,
        loser,
        winner_close,
        loser_close,
        allocation_event(
            winner["signal_id"],
            allocation_usd=0,
            reasons=("portfolio_cap",),
            portfolio_snapshot_id="p1",
            normalized_pnl_usd=winner_close["normalized_pnl_usd"],
        ),
        allocation_event(
            loser["signal_id"],
            allocation_usd=0,
            reasons=("weak_edge",),
            portfolio_snapshot_id="p1",
            normalized_pnl_usd=loser_close["normalized_pnl_usd"],
        ),
    ]
    ledger = PaperSignalLedger(tmp_path / "ledger.jsonl")
    ledger.append(events)
    report = conservation_report(ledger.read())
    assert report["missed_profitable_signal_ids"] == [winner["signal_id"]]
    assert report["prevented_nonprofitable_signal_ids"] == [loser["signal_id"]]


def test_conservation_exposes_missing_contours_and_zero_requires_reason():
    census = census_event(signal())
    report = conservation_report([census])
    assert report["conservation_ok"] is False
    assert report["missing_execution_signal_ids"] == [census["signal_id"]]
    assert report["missing_allocation_signal_ids"] == [census["signal_id"]]
    with pytest.raises(ValueError, match="explicit reason"):
        allocation_event(
            census["signal_id"],
            allocation_usd=0,
            portfolio_snapshot_id="p1",
        )


def test_non_executable_outcome_stays_in_all_signals_but_not_executable_pnl():
    census = census_event(signal())
    rejected = execution_event(
        census["signal_id"],
        status="rejected",
        reasons=("insufficient_depth",),
        entry_price=0.25,
        settlement_value=1.0,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=0,
        reasons=("not_executable",),
        portfolio_snapshot_id="p1",
    )
    report = conservation_report([census, rejected, allocation])
    assert report["all_signals_normalized_one_usd_pnl"] == 3.0
    assert report["executable_normalized_one_usd_pnl"] == 0.0
    assert report["allocated_pnl"] is None


def test_fill_override_changes_m2_without_rewriting_m1_quote_metric():
    census = census_event(signal())
    closed = execution_event(
        census["signal_id"],
        status="closed",
        entry_price=0.25,
        settlement_value=1.0,
        normalized_pnl_override_usd=2.5,
    )
    allocation = allocation_event(
        census["signal_id"],
        allocation_usd=1,
        reasons=("baseline",),
        portfolio_snapshot_id="p1",
        normalized_pnl_usd=closed["normalized_pnl_usd"],
    )
    report = conservation_report([census, closed, allocation])
    assert report["all_signals_normalized_one_usd_pnl"] == 3.0
    assert report["executable_normalized_one_usd_pnl"] == 2.5


def test_partial_final_jsonl_event_is_discarded_and_recovered(tmp_path):
    ledger = PaperSignalLedger(tmp_path / "ledger.jsonl")
    census = census_event(signal())
    ledger.path.write_bytes(b'{"partial":')
    result = ledger.append([census])
    assert result.appended == 1
    assert ledger.read() == [census]


def test_shared_event_id_index_avoids_duplicate_across_chunk_appends(tmp_path):
    ledger = PaperSignalLedger(tmp_path / "ledger.jsonl")
    first = census_event(signal(token="first"))
    second = census_event(signal(token="second"))
    known: set[str] = set()
    assert ledger.append([first], known_event_ids=known).appended == 1
    repeated = ledger.append([first, second], known_event_ids=known)
    assert (repeated.appended, repeated.duplicates) == (1, 1)
    assert known == {first["event_id"], second["event_id"]}


def test_empty_append_does_not_scan_existing_ledger(tmp_path, monkeypatch):
    ledger = PaperSignalLedger(tmp_path / "ledger.jsonl")
    ledger.append([census_event(signal())])

    def unexpected_scan():
        raise AssertionError("empty append must not scan the ledger")
        yield

    monkeypatch.setattr(ledger, "iter_events", unexpected_scan)
    result = ledger.append([])
    assert (result.appended, result.duplicates) == (0, 0)


def test_raw_payload_cannot_override_protected_event_envelope():
    poisoned = signal()
    poisoned.update(
        {
            "schema_version": "bad",
            "event_id": "bad",
            "event_type": "allocation",
            "signal_id": "bad",
        }
    )
    event = census_event(poisoned)
    assert event["schema_version"] == "paper_signal_ledger_v2"
    assert event["event_type"] == "census"
    assert event["event_id"] != "bad"
    assert event["signal_id"] != "bad"


def test_missing_timestamps_are_stable_and_financial_claims_stay_blocked():
    raw = signal()
    raw.pop("emitted_at_utc")
    raw.pop("source_cutoff_utc")
    first = census_event(raw)
    second = census_event(raw)
    assert first["signal_id"] == second["signal_id"]
    report = conservation_report([first])
    assert report["financial_claims_ready"] is False
    assert report["all_signals_unscored_or_open"] == 1


def test_conflicting_census_payloads_with_same_id_block_event_coverage():
    first = census_event(signal())
    second = {**first, "city": "Changed after identity"}
    second["event_id"] = "different-event"
    report = conservation_report([first, second])
    assert report["census_event_count"] == 2
    assert report["census"] == 1
    assert report["signal_id_collision_ids"] == [first["signal_id"]]
    assert report["event_coverage_ok"] is False


def test_unique_trade_report_collapses_repeated_snapshots_once():
    def snapshot(source_event_id, emitted_at, ask):
        return census_event(
            {
                "layer": 4,
                "generator": "degree_transition",
                "source_event_id": source_event_id,
                "emitted_at_utc": emitted_at,
                "source_cutoff_utc": emitted_at,
                "icao": "KSEA",
                "city": "Seattle",
                "local_date": "2026-07-24",
                "market_id": "seattle-july-24",
                "token_id": "yes76",
                "strategy": "degree_transition_candidate",
                "side": "YES",
                "bucket_low": 75,
                "bucket_high": 77,
                "unit": "F",
                "best_ask": ask,
            }
        )

    first = snapshot("book:1", "2026-07-24T10:00:00Z", 0.01)
    second = snapshot("book:2", "2026-07-24T10:05:00Z", 0.02)
    first_execution = execution_event(
        first["signal_id"],
        status="rejected",
        reasons=("full_ask_book_missing",),
        settlement_value=1,
        all_signals_entry_price=0.01,
        all_signals_fee_usd=0.01,
    )
    second_execution = execution_event(
        second["signal_id"],
        status="closed",
        entry_price=0.02,
        settlement_value=1,
        fee_usd=0.01,
        all_signals_entry_price=0.02,
        all_signals_fee_usd=0.01,
    )
    events = [
        first,
        first_execution,
        allocation_event(
            first["signal_id"],
            allocation_usd=0,
            reasons=("not_executable",),
            portfolio_snapshot_id="p1",
        ),
        second,
        second_execution,
        allocation_event(
            second["signal_id"],
            allocation_usd=0,
            reasons=("observation_only",),
            portfolio_snapshot_id="p1",
        ),
    ]
    grouped = conservation_report(
        events,
        include_unique_trades=True,
    )["unique_trade_report"]
    assert grouped["snapshot_rows"] == 2
    assert grouped["unique_trades"] == 1
    assert grouped["duplicate_snapshots_collapsed"] == 1
    assert grouped["research_first_observed"]["closed_scored"] == 1
    assert grouped["research_first_observed"]["pnl_after_costs_usd"] == 98.99
    assert grouped["book_executable_first"]["closed_scored"] == 1
    assert grouped["book_executable_first"]["pnl_after_costs_usd"] == 48.99
    assert grouped["trades"][0]["snapshot_count"] == 2
    assert grouped["trades"][0]["first_observed_price"] == 0.01
