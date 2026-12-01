from __future__ import annotations

import json
import hashlib

import pytest

from analysis.paper_signal_ledger import PaperSignalLedger
from scripts.paper_signal_accountant import (
    build_events,
    run,
    walk_full_bid,
    walk_one_usd_ask,
)


def signal(*, icao, token, ask, depth, settlement=None, fetch="ok"):
    return {
        "layer": 4,
        "generator": "test",
        "icao": icao,
        "city": icao,
        "local_date": "2026-07-24",
        "market_unit": "C",
        "bucket_c": 22,
        "bucket_interval_market_unit": {"low": 21.5, "high": 22.5},
        "side": "YES",
        "token_id": token,
        "captured_at_utc": f"2026-07-24T10:00:0{len(token)}Z",
        "fetch_status": fetch,
        "best_ask": ask,
        "ask_depth_usd": depth,
        "ask_levels": [{"price": ask, "shares": depth / ask}],
        "book_hash": f"book-{token}",
        "fees_enabled": False,
        "settlement_value": settlement,
        "official_result_confirmed": settlement is not None,
        "local_day_finished": settlement is not None,
        "weather_facts": {"date_aligned": True, "fresh": True},
    }


def test_every_input_gets_all_three_contours_without_filtering():
    rows = [
        signal(icao="UUWW", token="winner", ask=.25, depth=10, settlement=1),
        signal(icao="UUWW", token="other", ask=.20, depth=10, settlement=0),
        signal(icao="KSEA", token="stale", ask=.20, depth=10, fetch="error"),
    ]
    events = build_events(rows, portfolio_snapshot_id="p1", min_shares=1)
    assert len(events) == 9
    assert [row["event_type"] for row in events].count("census") == 3
    assert [row["event_type"] for row in events].count("execution") == 3
    assert [row["event_type"] for row in events].count("allocation") == 3
    allocations = [
        row for row in events if row["event_type"] == "allocation"
    ]
    by_signal = {row["signal_id"]: row for row in allocations}
    census_by_token = {
        row["token_id"]: row
        for row in events
        if row["event_type"] == "census"
    }
    assert by_signal[census_by_token["other"]["signal_id"]]["allocation_usd"] == 0
    assert by_signal[census_by_token["winner"]["signal_id"]]["allocation_usd"] == 0
    assert by_signal[census_by_token["winner"]["signal_id"]]["reasons"] == [
        "portfolio_lifecycle_not_implemented"
    ]
    assert by_signal[census_by_token["stale"]["signal_id"]]["reasons"] == [
        "not_executable_at_one_usd"
    ]


def test_run_is_idempotent_and_reports_missed_and_prevented(tmp_path):
    signals = tmp_path / "signals.jsonl"
    rows = [
        signal(icao="UUWW", token="loser", ask=.5, depth=10, settlement=0),
        signal(icao="UUWW", token="winner", ask=.5, depth=10, settlement=1),
    ]
    signals.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    ledger = tmp_path / "ledger.jsonl"
    report_path = tmp_path / "report.json"
    first = run(
        signals=signals,
        ledger_path=ledger,
        report_path=report_path,
        portfolio_snapshot_id="p1",
        min_shares=1,
    )
    second = run(
        signals=signals,
        ledger_path=ledger,
        report_path=report_path,
        portfolio_snapshot_id="p1",
        min_shares=1,
    )
    assert first["conservation_ok"] is True
    assert first["census"] == 2
    assert first["all_signals_normalized_one_usd_pnl"] == 0
    assert first["executable_normalized_one_usd_pnl"] == 0
    assert first["all_signals_without_largest_winner"] == -1
    assert first["executable_without_largest_winner"] == -1
    assert first["allocated_pnl"] is None
    assert first["portfolio_pnl_usd"] is None
    assert len(first["missed_profitable_signal_ids"]) == 1
    assert first["events_appended"] == 6
    assert second["events_appended"] == 0
    assert second["duplicate_events"] == 0
    assert second["census"] == 2
    assert second["safety"]["orders_sent"] is False


def test_source_manifest_proves_only_input_completeness(tmp_path):
    signals = tmp_path / "signals.jsonl"
    rows = [signal(icao="UUWW", token="one", ask=.2, depth=10)]
    signals.write_text(json.dumps(rows[0]) + "\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "emitted_rows": 1,
                "signals_sha256": hashlib.sha256(signals.read_bytes()).hexdigest(),
                "pre_filter_census": True,
                "cohort_id": "degree-transition:2026-07-24",
            }
        ),
        encoding="utf-8",
    )
    report = run(
        signals=signals,
        ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json",
        portfolio_snapshot_id="p1",
        source_manifest=manifest,
    )
    assert report["source_completeness"]["verified"] is True
    assert report["cohort_id"] == "degree-transition:2026-07-24"
    assert report["financial_claims_ready"] is False
    assert (
        "source_completeness_manifest_not_verified"
        not in report["financial_claims_blockers"]
    )


def test_bad_source_manifest_fails_without_advancing_state(tmp_path):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="one", ask=.2, depth=10)) + "\n"
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "emitted_rows": 1,
                "signals_sha256": "not-the-real-hash",
                "pre_filter_census": True,
                "cohort_id": "degree-transition:2026-07-24",
            }
        )
    )
    state = tmp_path / "incremental_state.json"
    ledger = tmp_path / "ledger.jsonl"
    with pytest.raises(ValueError, match="manifest verification failed"):
        run(
            signals=signals,
            ledger_path=ledger,
            report_path=tmp_path / "report.json",
            portfolio_snapshot_id="p1",
            source_manifest=manifest,
            state_path=state,
        )
    assert not state.exists()
    assert not ledger.exists()


def test_incomplete_but_valid_json_state_rebuilds_same_verified_cohort(tmp_path):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="one", ask=.2, depth=10)) + "\n"
    )
    manifest = tmp_path / "manifest.json"
    cohort = "degree-transition:2026-07-24"
    manifest.write_text(
        json.dumps(
            {
                "emitted_rows": 1,
                "signals_sha256": hashlib.sha256(
                    signals.read_bytes()
                ).hexdigest(),
                "pre_filter_census": True,
                "cohort_id": cohort,
            }
        )
    )
    state = tmp_path / "incremental_state.json"
    kwargs = dict(
        signals=signals,
        ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json",
        portfolio_snapshot_id="p1",
        source_manifest=manifest,
        state_path=state,
    )
    first = run(**kwargs)
    state.write_text(json.dumps({"cohort_id": cohort}))
    second = run(**kwargs)
    assert first["cohort_id"] == cohort
    assert second["cohort_id"] == cohort
    assert second["events_appended"] == 0
    assert second["duplicate_events"] == 3
    assert second["census"] == 1


def test_full_multilevel_book_walk_and_weather_fees_are_used():
    row = signal(
        icao="UUWW",
        token="fee-case",
        ask=.2,
        depth=10,
        settlement=1,
    )
    row["fees_enabled"] = True
    row["fee_schedule"] = {"taker_rate": .05}
    row["ask_levels"] = [
        {"price": .20, "shares": 2},
        {"price": .30, "shares": 2},
    ]
    events = build_events([row], portfolio_snapshot_id="p1", min_shares=1)
    execution = next(e for e in events if e["event_type"] == "execution")
    assert execution["execution_status"] == "closed"
    assert execution["entry_price"] > .20
    assert execution["fee_usd"] > 0


def test_full_book_walk_uses_best_prices_even_when_wire_levels_are_unsorted():
    average_entry, shares, _, ask_reasons = walk_one_usd_ask(
        [
            {"price": .40, "shares": 10},
            {"price": .20, "shares": 5},
        ]
    )
    assert ask_reasons == []
    assert average_entry == pytest.approx(.20)
    assert shares == pytest.approx(5)

    average_exit, _, bid_reasons = walk_full_bid(
        [
            {"price": .20, "shares": 5},
            {"price": .40, "shares": 5},
        ],
        shares=5,
    )
    assert bid_reasons == []
    assert average_exit == pytest.approx(.40)


def test_early_exit_without_complete_bid_walk_is_not_closed():
    row = signal(
        icao="UUWW",
        token="thin-exit",
        ask=.2,
        depth=10,
        settlement=None,
    )
    row["exit_price"] = .4
    row["bid_levels"] = [{"price": .4, "shares": 1}]
    events = build_events([row], portfolio_snapshot_id="p1", min_shares=1)
    execution = next(e for e in events if e["event_type"] == "execution")
    assert execution["execution_status"] == "rejected"
    assert "insufficient_full_bid_book" in execution["reasons"]


def test_missing_fee_schedule_is_visible_warning_not_hidden_filter():
    row = signal(
        icao="UUWW",
        token="fee-unknown",
        ask=.2,
        depth=10,
        settlement=None,
    )
    row["fees_enabled"] = None
    events = build_events([row], portfolio_snapshot_id="p1", min_shares=1)
    execution = next(e for e in events if e["event_type"] == "execution")
    assert execution["execution_status"] == "executable"
    assert execution["warnings"] == [
        "weather_fee_schedule_unverified_fallback_0_05"
    ]


def test_incremental_append_processes_only_new_rows(tmp_path):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="one", ask=.2, depth=10)) + "\n"
    )
    kwargs = dict(
        signals=signals, ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json", portfolio_snapshot_id="p1",
        min_shares=1, chunk_rows=1,
    )
    first = run(**kwargs)
    with signals.open("a") as stream:
        stream.write(
            json.dumps(signal(icao="KSEA", token="two", ask=.2, depth=10))
            + "\n"
        )
    second = run(**kwargs)
    assert first["census"] == 1
    assert second["census"] == 2
    assert second["events_appended"] == 3
    assert second["incremental_rows_processed"] == 2


def test_incremental_append_does_not_reload_the_historical_ledger(tmp_path, monkeypatch):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="one", ask=.2, depth=10)) + "\n"
    )
    kwargs = dict(
        signals=signals,
        ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json",
        portfolio_snapshot_id="p1",
        min_shares=1,
        chunk_rows=1,
    )
    run(**kwargs)
    with signals.open("a") as stream:
        stream.write(json.dumps(signal(icao="KSEA", token="two", ask=.2, depth=10)) + "\n")

    def fail_if_ledger_is_scanned(_self):
        raise AssertionError("incremental run must not rescan the whole ledger")

    monkeypatch.setattr(PaperSignalLedger, "iter_events", fail_if_ledger_is_scanned)
    report = run(**kwargs)
    assert report["events_appended"] == 3
    assert report["ledger_scan_mode"] == "incremental_cursor"


def test_atomic_snapshot_replacement_resumes_verified_manifest_cohort(
    tmp_path, monkeypatch
):
    signals = tmp_path / "signals.jsonl"
    manifest = tmp_path / "manifest.json"
    rows = [
        signal(icao="UUWW", token="one", ask=.2, depth=10),
        signal(icao="KSEA", token="two", ask=.2, depth=10),
    ]

    def write_snapshot(values):
        replacement = tmp_path / "signals.next"
        replacement.write_text(
            "".join(json.dumps(row) + "\n" for row in values),
            encoding="utf-8",
        )
        replacement.replace(signals)
        manifest.write_text(json.dumps({
            "emitted_rows": len(values),
            "signals_sha256": hashlib.sha256(signals.read_bytes()).hexdigest(),
            "pre_filter_census": True,
            "cohort_id": "degree-transition:2026-07-24",
        }))

    write_snapshot(rows)
    kwargs = dict(
        signals=signals,
        ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json",
        state_path=tmp_path / "state.json",
        source_manifest=manifest,
        portfolio_snapshot_id="p1",
        min_shares=1,
        chunk_rows=1,
        max_rows_per_run=1,
    )
    first = run(**kwargs)
    legacy_state = json.loads((tmp_path / "state.json").read_text())
    legacy_state["cohort_id"] += ":rollover:15"
    legacy_state.pop("source_manifest_cohort_id", None)
    (tmp_path / "state.json").write_text(json.dumps(legacy_state))
    write_snapshot(rows + [
        signal(icao="KATL", token="three", ask=.2, depth=10)
    ])

    def fail_if_ledger_is_scanned(_self):
        raise AssertionError("same verified logical source must not rescan ledger")

    monkeypatch.setattr(PaperSignalLedger, "iter_events", fail_if_ledger_is_scanned)
    second = run(**{**kwargs, "max_rows_per_run": 5})
    assert second["cohort_id"] == first["cohort_id"] + ":rollover:15"
    assert second["census"] == 3
    assert second["rows_processed_this_run"] == 2
    assert second["ledger_scan_mode"] == "incremental_cursor"
    assert second["source_identity_mode"] == "verified_manifest_cohort_and_cursor"


def test_incremental_run_obeys_bounded_work_budget(tmp_path):
    signals = tmp_path / "signals.jsonl"
    rows = [
        signal(icao="UUWW", token=f"row-{index}", ask=.2, depth=10)
        for index in range(3)
    ]
    signals.write_text("".join(json.dumps(row) + "\n" for row in rows))
    kwargs = dict(
        signals=signals,
        ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json",
        portfolio_snapshot_id="p1",
        min_shares=1,
        chunk_rows=2,
        max_rows_per_run=2,
    )
    first = run(**kwargs)
    assert first["rows_processed_this_run"] == 2
    assert first["remaining_source_rows"] == 1
    second = run(**kwargs)
    assert second["rows_processed_this_run"] == 1
    assert second["remaining_source_rows"] == 0
    assert second["census"] == 3


def test_truncation_rolls_to_a_new_cohort(tmp_path):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="original-long", ask=.2, depth=10))
        + "\n"
    )
    kwargs = dict(
        signals=signals, ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json", portfolio_snapshot_id="p1",
        min_shares=1,
    )
    first = run(**kwargs)
    signals.write_text(
        json.dumps(signal(icao="KSEA", token="x", ask=.2, depth=10)) + "\n"
    )
    second = run(**kwargs)
    assert second["cohort_id"] != first["cohort_id"]
    assert second["census"] == 1
    assert second["incremental_rows_processed"] == 1


def test_hot_path_does_not_use_path_read_bytes(tmp_path, monkeypatch):
    signals = tmp_path / "signals.jsonl"
    signals.write_text(
        json.dumps(signal(icao="UUWW", token="one", ask=.2, depth=10)) + "\n"
    )
    monkeypatch.setattr(
        type(signals), "read_bytes",
        lambda self: (_ for _ in ()).throw(AssertionError("read_bytes forbidden")),
    )
    report = run(
        signals=signals, ledger_path=tmp_path / "ledger.jsonl",
        report_path=tmp_path / "report.json", portfolio_snapshot_id="p1",
        min_shares=1,
    )
    assert report["census"] == 1
