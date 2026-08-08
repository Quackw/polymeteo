from __future__ import annotations

import json
from pathlib import Path

from work.build_missed_opportunity_shadow_v1 import (
    build_rows,
    daily_report,
    incremental_records,
    retain_material_transitions,
)


def record(*, token: str = "token-a", executable: bool = True, selected: bool = False):
    economics = {
        "entry_status": "executable" if executable else "not_executable",
        "entry_rejection": None if executable else "stale",
        "allocated_stake_usd": 1.0 if executable else None,
        "shares": 5.0 if executable else None,
        "entry_fee_usd": 0.02 if executable else 0.0,
        "expected_settlement_pnl_usd": 0.20 if executable else None,
        "exit_status": "missing_bid",
        "fill": {"fully_filled": executable, "average_ask": 0.20 if executable else None},
    }
    candidate = {
        "strategy": "EARLY_FORECAST_VALUE",
        "token_id": token,
        "side": "YES",
        "bucket_label": "32°C",
        "probability": 0.25,
        "economics": economics,
        "monetary_shadow_contract": {"status": "ELIGIBLE", "reasons": []},
    }
    return {
        "events": [{
            "icao": "WSSS",
            "local_date": "2026-08-08",
            "event_slug": "wsss-aug-8",
            "decision_at_utc": "2026-08-08T06:00:00+00:00",
            "capture_generation_id": "gen-1",
            "strategy_observations": {
                "EARLY_FORECAST_VALUE": {
                    "status": "OBSERVED",
                    "reasons": [],
                    "candidate": candidate,
                }
            },
            "single_monetary_shadow_selection": candidate if selected else None,
        }]
    }


def test_profitable_exact_settlement_is_only_potential_research_miss() -> None:
    rows = build_rows(
        [record()],
        settlement_cache={"wsss-aug-8": {"resolution_status": "resolved", "token_settlements": {"token-a": 1.0}}},
    )
    assert len(rows) == 1
    assert rows[0]["classification"] == "POTENTIALLY_MISSED_RESEARCH"
    assert rows[0]["research_hold_to_settlement_pnl_after_entry_costs_usd"] == 3.98
    assert rows[0]["decision_error_claimed"] is False
    assert rows[0]["decision_influence"] is False


def test_stale_entry_is_correctly_skipped_and_never_draws_pnl() -> None:
    rows = build_rows(
        [record(executable=False)],
        settlement_cache={"wsss-aug-8": {"resolution_status": "resolved", "token_settlements": {"token-a": 1.0}}},
    )
    assert rows[0]["classification"] == "CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"
    assert rows[0]["research_hold_to_settlement_pnl_after_entry_costs_usd"] is None
    assert "stale_book" in rows[0]["reason_classes"]


def test_selected_eligible_candidate_is_not_missed() -> None:
    rows = build_rows([record(selected=True)], settlement_cache={})
    assert rows == []


def test_unresolved_outcome_stays_no_evidence() -> None:
    rows = build_rows([record()], settlement_cache={"wsss-aug-8": {"resolution_status": "open"}})
    assert rows[0]["classification"] == "UNRESOLVED_NO_OFFICIAL_TOKEN_OUTCOME"
    assert rows[0]["official_token_outcome"] == "NO_EVIDENCE"


def test_daily_report_allows_only_aggregate_insight() -> None:
    rows = build_rows(
        [record(token=f"token-{index}") for index in range(5)],
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {f"token-{index}": 0.0 for index in range(5)},
            }
        },
    )
    report = daily_report(rows, report_date="2026-08-08")
    assert report["schema_version"] == "missed_opportunity_daily_report_v3"
    assert report["candidate_evaluation_rows"] == 5
    assert report["missed_candidate_evaluations"] == 5
    assert report["unique_candidate_paths"] == 5
    assert report["unique_station_dates"] == 1
    assert report["unique_decision_snapshots"] == 1
    assert report["provably_executable_at_decision"] == 5
    assert report["provably_executable_unique_candidate_paths"] == 5
    assert report["counting_contract"]["not_a_trade_count"] is True
    assert report["telegram_daily_insight"]["eligible"] is True
    assert report["telegram_daily_insight"]["aggregate_only"] is True
    assert report["telegram_daily_insight"]["individual_missed_cards_allowed"] is False
    assert report["telegram_daily_insight"]["delivery_authority"] is False


def test_daily_report_separates_repeated_evaluations_from_unique_candidates() -> None:
    first = build_rows([record()], settlement_cache={})[0]
    second_record = record()
    second_record["events"][0]["decision_at_utc"] = "2026-08-08T06:05:00+00:00"
    second_record["events"][0]["capture_generation_id"] = "gen-2"
    second = build_rows([second_record], settlement_cache={})[0]

    report = daily_report([first, second], report_date="2026-08-08")

    assert report["candidate_evaluation_rows"] == 2
    assert report["unique_candidate_paths"] == 1
    assert report["unique_station_dates"] == 1
    assert report["unique_decision_snapshots"] == 2
    assert report["provably_executable_evaluations"] == 2
    assert report["provably_executable_unique_candidate_paths"] == 1
    assert report["telegram_daily_insight"]["eligible"] is False


def test_derived_ledger_suppresses_unchanged_generation_only_repeats() -> None:
    first = build_rows([record()], settlement_cache={})[0]
    second_record = record()
    second_record["events"][0]["decision_at_utc"] = "2026-08-08T06:05:00+00:00"
    second_record["events"][0]["capture_generation_id"] = "gen-2"
    unchanged = build_rows([second_record], settlement_cache={})[0]

    retained, suppressed = retain_material_transitions(
        [unchanged], existing_rows=[first]
    )

    assert retained == []
    assert suppressed == 1

    second_record["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["probability"] = 0.30
    changed = build_rows([second_record], settlement_cache={})[0]
    retained, suppressed = retain_material_transitions(
        [changed], existing_rows=[first]
    )
    assert len(retained) == 1
    assert suppressed == 0
    assert retained[0]["evaluation_fingerprint"] != first["evaluation_fingerprint"]


def test_daily_pnl_scores_first_executable_candidate_path_once_after_close() -> None:
    first = build_rows([record()], settlement_cache={})[0]
    later_record = record()
    later_record["events"][0]["decision_at_utc"] = "2026-08-08T06:05:00+00:00"
    later_record["events"][0]["capture_generation_id"] = "gen-2"
    later_record["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["economics"]["entry_fee_usd"] = 0.03
    later = build_rows([later_record], settlement_cache={})[0]

    report = daily_report(
        [first, later],
        report_date="2026-08-08",
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )

    assert report["candidate_evaluation_rows"] == 2
    assert report["unique_candidate_paths"] == 1
    assert report["officially_scored_unique_candidate_paths"] == 1
    assert report["hypothetical_hold_to_settlement_pnl_after_entry_costs_usd"] == 3.98
    assert report["unique_candidate_current_classification_counts"] == {
        "POTENTIALLY_MISSED_RESEARCH": 1,
    }


def test_incremental_reader_suppresses_backlog_then_reads_one_append(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-08.jsonl"
    journal.write_text(json.dumps({"record_id": "old"}) + "\n", encoding="utf-8")

    rows, state = incremental_records([journal], state={})
    assert rows == []
    assert state["last_scan_records"] == 0
    assert state["backlog_suppressed_paths"] == [str(journal)]

    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"record_id": "new"}) + "\n")
    rows, state = incremental_records([journal], state=state)
    assert [row["record_id"] for row in rows] == ["new"]
    assert state["last_scan_records"] == 1


def test_incremental_reader_retries_partial_eof_line(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-08.jsonl"
    journal.write_text("", encoding="utf-8")
    _, state = incremental_records([journal], state={})
    with journal.open("ab") as stream:
        stream.write(b'{"record_id":"partial"')
    rows, partial_state = incremental_records([journal], state=state)
    assert rows == []
    with journal.open("ab") as stream:
        stream.write(b"}\n")
    rows, _ = incremental_records([journal], state=partial_state)
    assert [row["record_id"] for row in rows] == ["partial"]
