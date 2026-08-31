from __future__ import annotations

import json
from pathlib import Path

from work.build_missed_opportunity_shadow_v1 import (
    LedgerProjectionStore,
    _jsonl_from_offset,
    _append_jsonl_rows,
    build_rows,
    build_settlement_transition_rows,
    daily_report,
    incremental_candidate_rows,
    incremental_records,
    retain_material_transitions,
    retain_material_transitions_from_projection,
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
    assert report["schema_version"] == "missed_opportunity_daily_report_v5"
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
    assert report["potentially_missed_research_pnl_after_entry_costs_usd"] == 3.98
    assert report["correctly_skipped_after_outcome_pnl_if_taken_usd"] == 0.0
    assert report["largest_potentially_missed_research_pnl_usd"] == 3.98
    assert report["unique_candidate_current_classification_counts"] == {
        "POTENTIALLY_MISSED_RESEARCH": 1,
    }
    assert report["potentially_missed_research_candidate_paths"] == [
        report["officially_scored_candidate_paths"][0]
    ]
    detail = report["officially_scored_candidate_paths"][0]
    assert detail["station"] == "WSSS"
    assert detail["first_proven_executable_decision_at_utc"] == (
        "2026-08-08T06:00:00+00:00"
    )
    assert detail["entry_execution"] == {
        "average_executable_ask": 0.2,
        "shares": 5.0,
        "principal_usd": 1.0,
        "entry_fee_usd": 0.02,
    }
    assert detail["decision_error_claimed"] is False
    assert detail["decision_influence"] is False
    assert detail["causal_miss_status"] == (
        "CAUSALLY_AUDITABLE_POTENTIAL_MISS_RESEARCH"
    )
    assert report["causally_auditable_potential_miss_count"] == 1
    assert report["officially_scored_unique_token_exposures"] == 1
    cohort = report["early_forecast_positive_edge_forward_cohort"]
    assert cohort["candidate_count"] == 0
    assert cohort["profit_proven"] is False


def test_daily_report_uses_global_first_execution_across_utc_report_boundary() -> None:
    first_record = record()
    first_record["events"][0]["decision_at_utc"] = "2026-08-07T23:59:00+00:00"
    first_record["events"][0]["capture_generation_id"] = "gen-before-midnight"
    first_record["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["economics"]["exit_status"] = "executable"
    first = build_rows([first_record], settlement_cache={})[0]
    later_record = record()
    later_record["events"][0]["decision_at_utc"] = "2026-08-08T00:01:00+00:00"
    later_record["events"][0]["capture_generation_id"] = "gen-after-midnight"
    later_record["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["economics"]["fill"]["average_ask"] = 0.90
    later_record["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["economics"]["shares"] = 1.11111111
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

    detail = report["officially_scored_candidate_paths"][0]
    assert report["candidate_evaluation_rows"] == 1
    assert detail["first_proven_executable_decision_at_utc"] == (
        "2026-08-07T23:59:00+00:00"
    )
    assert detail["entry_execution"]["average_executable_ask"] == 0.2
    assert report["hypothetical_hold_to_settlement_pnl_after_entry_costs_usd"] == 3.98
    assert report["early_forecast_positive_edge_forward_cohort"][
        "candidate_count"
    ] == 1


def test_profitable_outcome_without_source_proof_is_not_a_causal_miss() -> None:
    value = build_rows(
        [record()],
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )[0]
    value["known_at_decision"]["observer_status"] = "NO_EVIDENCE"
    value["reason_classes"] = ["source_or_passport_incomplete"]

    report = daily_report([value], report_date="2026-08-08")

    detail = report["officially_scored_candidate_paths"][0]
    assert detail["causal_miss_status"] == (
        "PROFITABLE_COUNTERFACTUAL_NO_CAUSAL_PROOF"
    )
    assert report["causally_auditable_potential_miss_count"] == 0
    assert report["early_forecast_positive_edge_forward_cohort"][
        "candidate_count"
    ] == 0


def test_missing_forward_calibration_never_becomes_a_causal_miss() -> None:
    value = build_rows(
        [record()],
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )[0]
    value["raw_reasons"] = ["forecast_only_requires_causal_forward_calibration"]

    report = daily_report([value], report_date="2026-08-08")

    detail = report["officially_scored_candidate_paths"][0]
    assert detail["causal_miss_status"] == (
        "PROFITABLE_COUNTERFACTUAL_NO_CAUSAL_PROOF"
    )
    assert detail["causal_miss_reasons"] == [
        "decision_strategy_causal_gate_not_proven"
    ]
    assert report["causally_auditable_potential_miss_count"] == 0


def test_reversible_positive_edge_early_forecast_enters_forward_cohort() -> None:
    source = record()
    source["events"][0]["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]["economics"]["exit_status"] = "executable"
    value = build_rows(
        [source],
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )[0]
    value["raw_reasons"] = [
        "forecast_only_requires_causal_forward_calibration",
        "not_selected_by_frozen_formula",
    ]
    value["reason_classes"] = ["not_selected_by_frozen_formula"]

    report = daily_report([value], report_date="2026-08-08")

    cohort = report["early_forecast_positive_edge_forward_cohort"]
    assert cohort["candidate_count"] == 1
    assert cohort["officially_scored_count"] == 1
    assert cohort["officially_scored_wins"] == 1
    assert cohort["officially_scored_pnl_after_entry_costs_usd"] == 3.98
    assert cohort["independent_market_dates"] == 1
    assert cohort["mean_model_probability"] == 0.25
    assert cohort["observed_hit_rate"] == 1.0
    assert cohort["expected_wins_from_model"] == 0.25
    assert cohort["calibration_gap_observed_minus_expected"] == 0.75
    assert cohort["calibration_readiness"] == "NO_EVIDENCE"
    assert cohort["profit_proven"] is False


def test_run_aligned_fallback_is_kept_as_separate_forward_paper_variant() -> None:
    source = record()
    event = source["events"][0]
    event["source_probability_formula_version"] = (
        "market_interval_exact_run_calibrated_normal_v3"
    )
    event["model"] = {
        "calibration_method": "fallback",
        "calibration_sample_size": 0,
        "calibration_compatibility": {
            "status": "BROKEN",
            "reason": (
                "calibration_anchor_run_incompatible_with_forecast_horizon"
            ),
        },
    }
    candidate = event["strategy_observations"]["EARLY_FORECAST_VALUE"][
        "candidate"
    ]
    candidate["economics"]["exit_status"] = "executable"
    candidate["monetary_shadow_contract"] = {
        "status": "OBSERVATION_ONLY",
        "reasons": [
            "probability_surface_not_calibrated",
            "calibration_model_horizon_compatibility_not_proven",
            "forecast_only_requires_causal_forward_calibration",
        ],
    }
    value = build_rows([source], settlement_cache={})[0]

    report = daily_report([value], report_date="2026-08-08")

    cohort = report["early_forecast_positive_edge_forward_cohort"]
    assert cohort["candidate_count"] == 1
    detail = cohort["candidate_paths"][0]
    assert detail["calibration_variant"] == (
        "RUN_ALIGNED_UNCALIBRATED_FALLBACK"
    )
    assert detail["probability_formula_version"] == (
        "market_interval_exact_run_calibrated_normal_v3"
    )
    assert detail["calibration_compatibility_reason"] == (
        "calibration_anchor_run_incompatible_with_forecast_horizon"
    )
    assert detail["decision_influence"] is False


def test_report_deduplicates_same_token_across_strategy_paths() -> None:
    first = build_rows([record()], settlement_cache={})[0]
    duplicate = dict(first)
    duplicate["strategy"] = "SECOND_STRATEGY"
    duplicate["candidate_path_id"] = "different-path"

    report = daily_report(
        [first, duplicate],
        report_date="2026-08-08",
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )

    assert report["officially_scored_unique_candidate_paths"] == 2
    assert report["officially_scored_unique_token_exposures"] == 1
    assert report["profitable_unique_token_exposures"] == 1
    assert report["deduplicated_token_exposure_pnl_after_entry_costs_usd"] == 3.98


def test_official_close_materializes_append_only_research_transition() -> None:
    unresolved = build_rows([record()], settlement_cache={})[0]
    transitions = build_settlement_transition_rows(
        [unresolved],
        settlement_cache={
            "wsss-aug-8": {
                "resolution_status": "resolved",
                "token_settlements": {"token-a": 1.0},
            }
        },
    )

    assert len(transitions) == 1
    transition = transitions[0]
    assert transition["decision_at_utc"] == unresolved["decision_at_utc"]
    assert transition["known_at_decision"] == unresolved["known_at_decision"]
    assert transition["classification"] == "POTENTIALLY_MISSED_RESEARCH"
    assert transition["research_hold_to_settlement_pnl_after_entry_costs_usd"] == 3.98
    assert transition["decision_error_claimed"] is False
    assert transition["decision_influence"] is False
    assert transition["orders_sent"] is False
    assert transition["telegram_trade_action"] is False

    retained, suppressed = retain_material_transitions(
        transitions, existing_rows=[unresolved]
    )
    assert retained == transitions
    assert suppressed == 0
    retained, suppressed = retain_material_transitions(
        transitions, existing_rows=[unresolved, transition]
    )
    assert retained == []
    assert suppressed == 1


def test_streaming_ledger_inputs_match_materialized_report_and_transitions() -> None:
    unresolved = build_rows([record()], settlement_cache={})[0]
    later_record = record(token="token-b")
    later_record["events"][0]["decision_at_utc"] = "2026-08-08T06:05:00+00:00"
    later = build_rows([later_record], settlement_cache={})[0]
    ledger = [unresolved, later]
    cache = {
        "wsss-aug-8": {
            "resolution_status": "resolved",
            "token_settlements": {"token-a": 1.0, "token-b": 0.0},
        }
    }

    assert daily_report(
        (row for row in ledger),
        report_date="2026-08-08",
        settlement_cache=cache,
    ) == daily_report(
        ledger,
        report_date="2026-08-08",
        settlement_cache=cache,
    )
    assert build_settlement_transition_rows(
        (row for row in ledger), settlement_cache=cache
    ) == build_settlement_transition_rows(ledger, settlement_cache=cache)


def test_batched_jsonl_append_preserves_individual_rows(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    rows = [{"id": 1}, {"id": 2}]

    assert _append_jsonl_rows(ledger, (row for row in rows)) == 2
    assert [json.loads(line) for line in ledger.read_text().splitlines()] == rows


def test_active_ledger_tail_recovery_retries_partial_record(tmp_path: Path) -> None:
    ledger = tmp_path / "active.jsonl"
    ledger.write_bytes(b'{"id":1}\n{"id":2')

    rows, offset = _jsonl_from_offset(ledger, offset=0)
    assert rows == [{"id": 1}]
    assert offset == len(b'{"id":1}\n')
    with ledger.open("ab") as stream:
        stream.write(b"}\n")
    rows, final_offset = _jsonl_from_offset(ledger, offset=offset)
    assert rows == [{"id": 2}]
    assert final_offset == ledger.stat().st_size


def test_sqlite_projection_matches_full_report_and_dedup(tmp_path: Path) -> None:
    first = build_rows([record(token="token-a")], settlement_cache={})[0]
    second = build_rows(
        [record(token="token-b", executable=False)], settlement_cache={}
    )[0]
    rows = [first, dict(first), second]
    projection_path = tmp_path / "projection.sqlite3"
    with LedgerProjectionStore(projection_path) as store:
        store.initialize_schema()
        store.set_metadata("report_date_utc", "2026-08-08")
        assert store.merge_rows(
            rows, retained_report_dates={"2026-08-08"}
        ) == 3
        compact = daily_report(
            store.report_rows(report_date="2026-08-08"),
            report_date="2026-08-08",
        )
        legacy = daily_report(rows, report_date="2026-08-08")
        compact.pop("generated_at_utc")
        legacy.pop("generated_at_utc")
        assert compact == legacy
        retained, suppressed = retain_material_transitions_from_projection(
            [dict(first)],
            projection={
                "latest_fingerprint_by_path": store.latest_fingerprints()
            },
        )
        assert retained == []
        assert suppressed == 1
        assert store.stats() == {
            "candidate_paths": 2,
            "daily_rows": 3,
            "source_rows": 3,
        }
        assert len(list(store.unsettled_global_rows())) == 1
        transition = build_settlement_transition_rows(
            store.unsettled_global_rows(),
            settlement_cache={
                "wsss-aug-8": {
                    "resolution_status": "resolved",
                    "token_settlements": {"token-a": 1.0},
                }
            },
        )[0]
        store.merge_rows(
            [transition], retained_report_dates={"2026-08-08"}
        )
        assert list(store.unsettled_global_rows()) == []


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


def test_incremental_projection_matches_materialized_source_records(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-08.jsonl"
    source_records = [record(token="token-a"), record(token="token-b")]
    journal.write_text(
        "".join(json.dumps(value) + "\n" for value in source_records),
        encoding="utf-8",
    )

    projected, state = incremental_candidate_rows(
        [journal],
        state={},
        settlement_cache={},
        backfill=True,
    )

    assert projected == build_rows(source_records, settlement_cache={})
    assert state["last_scan_records"] == 2
