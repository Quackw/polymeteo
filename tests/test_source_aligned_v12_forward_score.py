import copy
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/score_source_aligned_v12_forward.py"
SPEC = importlib.util.spec_from_file_location("v12_forward_score", SCRIPT)
assert SPEC and SPEC.loader
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def config():
    return {
        "epoch_id": "epoch-1",
        "frozen_at_utc": "2026-08-06T12:00:00Z",
        "selection_formula": "normalized_source_weather_then_executable_economics",
        "atomic_probability_formula_version": "market_interval_normal_calibrated_v1",
        "required_official_closures": 2,
        "required_independent_local_dates": 2,
    }


def record(station, market_date, generated, *, label="31", side="YES"):
    role = "current_yes"
    roles = (
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    )
    alternatives = {
        candidate_role: {
            "role": candidate_role,
            "side": "NO" if candidate_role == "current_no" else "YES",
            "bucket_label": label,
            "bucket_market_unit": 31,
            "weather_probability": 0.6,
            "expected_settlement_pnl_usd": 0.1,
            "quote": {
                "token_id": f"token-{candidate_role}",
                "capture_generation_id": f"gen-{station}-{market_date}",
                "captured_at_utc": generated,
                "best_ask": 0.5,
                "best_bid": 0.4,
                "ask_depth_usd": 10.0,
                "bid_depth_usd": 8.0,
                "spread": 0.1,
                "bucket_interval_c": {"low": 30.5, "high": 31.5},
            },
            "execution": {
                "entry_execution_status": "executable",
                "shares": 2.0,
                "stake_usd": 1.0,
                "entry_fee_usd": 0.02,
            },
        }
        for candidate_role in roles
    }
    return {
        "board_generated_at_utc": generated,
        "capture_generation_id": f"gen-{station}-{market_date}",
        "atomic_probability_formula_version": "market_interval_normal_calibrated_v1",
        "selection_events": [{
            "icao": station,
            "local_date": market_date,
            "event_slug": f"event-{station}-{market_date}",
            "capture_generation_id": f"gen-{station}-{market_date}",
            "source_status": "complete",
            "source_integrity": {"status": "PROVEN"},
            "weather": {
                "settlement_station": station,
                "running_daily_max_c": 30.0,
                "source_observed_at_utc": generated,
            },
            "probability_surface": {"rows": []},
            "timing_passport": {
                "status": "causal_available",
                "phase": "AFTER_EXPECTED_WINDOW",
                "minutes_to_peak": {"p90": -10},
            },
            "promotion_gate": {"status": "replay_ready", "reasons": []},
            "all_observations_retained": True,
            "single_monetary_shadow_selection": {
                "role": role,
                "bucket_label": label,
                "side": side,
                "selection_formula": "normalized_source_weather_then_executable_economics",
            },
            "alternatives": alternatives,
        }],
    }


def closeouts(*keys):
    return {
        "passports": {
            key: {
                "status": "PROVEN",
                "official_daily_max_c": 31.0,
                "bucket_rule": "nearest_integer",
                "market_temperature_unit": "C",
            }
            for key in keys
        }
    }


def write_journal(path: Path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_pre_freeze_key_never_migrates_into_forward_cohort(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(
        journal,
        record("CYYZ", "2026-08-06", "2026-08-06T11:00:00Z"),
        record("CYYZ", "2026-08-06", "2026-08-06T13:00:00Z"),
        record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"),
    )
    state = score.initial_state(config())
    assert score.ingest(journal.parent, state) == []
    report = score.build(config(), state, closeouts("CYYZ|2026-08-06", "LIMC|2026-08-06"))
    assert report["backfill_diagnostic"]["summary"]["first_selection_cases"] == 1
    assert report["forward"]["summary"]["first_selection_cases"] == 1
    assert report["forward"]["cases"][0]["station"] == "LIMC"


def test_forward_case_retains_weather_timing_and_all_four_books(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(
        journal,
        record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"),
    )
    state = score.initial_state(config())
    assert score.ingest(journal.parent, state) == []
    row = state["first_selections"]["LIMC|2026-08-06"]
    evidence = row["event"]["decision_evidence"]
    assert score.decision_evidence_valid(row) is True
    assert evidence["weather"]["settlement_station"] == "LIMC"
    assert evidence["timing_passport"]["phase"] == "AFTER_EXPECTED_WINDOW"
    assert set(evidence["alternatives"]) == {
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    }
    assert evidence["alternatives"]["current_yes"]["quote"][
        "best_ask"
    ] == 0.5
    assert evidence["alternatives"]["current_yes"]["quote"][
        "best_bid"
    ] == 0.4


def test_forward_score_attributes_early_cheap_low_probability_loss(
    tmp_path: Path,
):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    source = record(
        "KORD", "2026-08-07", "2026-08-06T13:01:00Z",
        label="80",
    )
    event = source["selection_events"][0]
    event["timing_passport"].update({
        "phase": "BEFORE_EXPECTED_WINDOW",
        "minutes_to_peak": {"p10": 649, "p50": 829, "p90": 1009},
    })
    alternative = event["alternatives"]["current_yes"]
    alternative["weather_probability"] = 0.0823575
    alternative["quote"].update({
        "best_ask": 0.03, "best_bid": 0.02,
        "bid_depth_usd": 12.0, "spread": 0.01,
        "bucket_interval_c": {"low": 26.5, "high": 27.5},
    })
    alternative["execution"].update({
        "average_executable_ask": 0.03, "best_bid": 0.02,
        "bid_depth_usd": 12.0, "spread": 0.01,
        "two_sided_book_status": "executable",
    })
    event["weather"]["operational_running_daily_max_c"] = 27.2
    write_journal(journal, source)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(
        config(), state,
        {"passports": {"KORD|2026-08-07": {
            "status": "PROVEN", "official_daily_max_c": 30.5,
            "bucket_rule": "nearest_integer", "market_temperature_unit": "F",
        }}},
    )

    row = report["forward"]["cases"][0]
    diagnostics = row["selected_decision_diagnostics"]
    assert diagnostics["decision_influence"] is False
    assert diagnostics["minutes_to_p10"] == 649.0
    assert diagnostics["average_executable_ask"] == 0.03
    assert diagnostics["tags"] == [
        "cheap_low_probability_selection",
        "selected_weather_probability_below_10pct",
        "selection_before_expected_peak_window",
        "selection_more_than_120m_before_p10",
    ]
    outcome = report["forward"]["summary"][
        "scored_diagnostic_outcomes"
    ]["selection_more_than_120m_before_p10"]
    assert outcome["cases"] == 1
    assert outcome["losses"] == 1
    assert outcome["hold_pnl_after_entry_costs_usd"] == -1.02


def test_selection_diagnostics_are_observation_only_and_do_not_change_score():
    source = record(
        "KORD", "2026-08-07", "2026-08-06T13:01:00Z",
        label="80",
    )
    compact = score.compact_selection(source, source["selection_events"][0])
    event_before = copy.deepcopy(compact["event"])
    official = {
        "status": "PROVEN",
        "official_daily_max_c": 31.0,
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }
    score_before = score.score_v12(compact["event"], official)
    diagnostics = score.selected_decision_diagnostics(
        compact, score_before,
    )
    score_after = score.score_v12(compact["event"], official)

    assert compact["event"] == event_before
    assert score_after == score_before
    assert diagnostics["decision_influence"] is False
    assert diagnostics["all_observations_retained"] is True


def test_pnl_concentration_exposes_single_lucky_case_without_changing_gate():
    rows = [
        {
            "station": "KSFO",
            "market_date": "2026-08-07",
            "score": {"hold_pnl_after_entry_costs_usd": 32.284833},
        },
        {
            "station": "KLAX",
            "market_date": "2026-08-07",
            "score": {"hold_pnl_after_entry_costs_usd": -1.04963},
        },
        {
            "station": "KSEA",
            "market_date": "2026-08-07",
            "score": {"hold_pnl_after_entry_costs_usd": -1.04654},
        },
        {
            "station": "CYYZ",
            "market_date": "2026-08-07",
            "score": {"hold_pnl_after_entry_costs_usd": -10.471164},
        },
    ]

    evidence = score.pnl_concentration_evidence(rows)

    assert evidence["status"] == "SINGLE_CASE_DOMINATED"
    assert evidence["total_pnl_after_entry_costs_usd"] == 19.717499
    assert evidence["best_case"] == {
        "station": "KSFO",
        "market_date": "2026-08-07",
        "pnl_after_entry_costs_usd": 32.284833,
    }
    assert evidence["pnl_excluding_best_case_usd"] == -12.567334
    assert evidence["best_case_share_of_positive_gross_pnl"] == 1.0
    assert evidence["decision_influence"] is False


def test_four_way_counterfactual_scores_same_generation_alternatives():
    source = record(
        "LIMC", "2026-08-07", "2026-08-06T13:01:00Z",
        label="31",
    )
    compact = score.compact_selection(
        source, source["selection_events"][0]
    )
    official = {
        "status": "PROVEN",
        "official_daily_max_c": 31.0,
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }

    evidence = score.score_four_way_counterfactuals(
        compact["event"], official,
    )

    assert set(evidence["scores"]) == set(score.ROLE_ORDER)
    assert evidence["scores"]["current_yes"]["won"] is True
    assert evidence["scores"]["current_no"]["won"] is False
    assert evidence["scores"]["higher_step_1_yes"]["won"] is True
    assert evidence["scores"]["higher_step_2_yes"]["won"] is True
    assert evidence["same_generation_required"] is True
    assert evidence["decision_influence"] is False


def test_four_way_counterfactual_rejects_mixed_capture_generation():
    source = record(
        "LIMC", "2026-08-07", "2026-08-06T13:01:00Z",
        label="31",
    )
    compact = score.compact_selection(
        source, source["selection_events"][0]
    )
    compact["event"]["decision_evidence"]["alternatives"][
        "higher_step_1_yes"
    ]["quote"]["capture_generation_id"] = "different-generation"
    decision_evidence = compact["event"]["decision_evidence"]
    evidence_material = dict(decision_evidence)
    evidence_material.pop("evidence_sha256", None)
    decision_evidence["evidence_sha256"] = score.hashlib.sha256(
        score.canonical_json(evidence_material).encode("utf-8")
    ).hexdigest()
    official = {
        "status": "PROVEN",
        "official_daily_max_c": 31.0,
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }

    evidence = score.score_four_way_counterfactuals(
        compact["event"], official,
    )

    rejected = evidence["scores"]["higher_step_1_yes"]
    assert rejected["status"] == "NO_EVIDENCE"
    assert rejected["reason"] == "alternative_generation_mismatch"
    assert evidence["scores"]["current_yes"]["status"] == "scored"


def test_forward_score_attributes_expensive_no_and_missing_exit(
    tmp_path: Path,
):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    source = record(
        "KHOU", "2026-08-07", "2026-08-06T13:01:00Z",
        label="86", side="NO",
    )
    event = source["selection_events"][0]
    event["single_monetary_shadow_selection"]["role"] = "current_no"
    event["promotion_gate"] = {
        "status": "not_ready",
        "reasons": ["current_no_timing_conditioning_not_calibrated"],
    }
    alternative = event["alternatives"]["current_no"]
    alternative["weather_probability"] = 0.9999
    alternative["quote"].update({
        "best_ask": 0.998, "best_bid": None,
        "bid_depth_usd": 0.0, "spread": None,
    })
    alternative["execution"].update({
        "average_executable_ask": 0.998, "best_bid": None,
        "bid_depth_usd": 0.0, "spread": None,
        "two_sided_book_status": "entry_only",
    })
    write_journal(journal, source)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(
        config(), state, closeouts("KHOU|2026-08-07")
    )

    diagnostics = report["forward"]["cases"][0][
        "selected_decision_diagnostics"
    ]
    assert diagnostics["tags"] == [
        "entry_ask_at_or_above_95c",
        "entry_exit_bid_not_executable",
        "promotion_gate_not_ready_at_selection",
    ]
    assert diagnostics["promotion_reasons"] == [
        "current_no_timing_conditioning_not_calibrated"
    ]


def test_legacy_forward_state_backfills_exact_decision_evidence_once(
    tmp_path: Path,
):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    source_record = record(
        "LIMC", "2026-08-06", "2026-08-06T13:01:00Z"
    )
    write_journal(journal, source_record)
    state = score.initial_state(config())
    compact = score.compact_selection(
        source_record, source_record["selection_events"][0]
    )
    compact["event"].pop("decision_evidence")
    state["first_selections"]["LIMC|2026-08-06"] = compact
    original = journal.read_bytes()

    assert score.backfill_decision_evidence(
        journal.parent,
        state,
        eligible_after_utc=config()["frozen_at_utc"],
    ) == []
    row = state["first_selections"]["LIMC|2026-08-06"]
    assert score.decision_evidence_valid(row) is True
    migration = state["decision_evidence_backfill"]
    assert migration["proven_station_dates"] == ["LIMC|2026-08-06"]
    assert migration["no_evidence_station_dates"] == []
    assert migration["rows_scanned"] == 1
    assert migration["journal_mutated"] is False
    assert journal.read_bytes() == original

    first_attempted = migration["attempted_at_utc"]
    assert score.backfill_decision_evidence(
        journal.parent,
        state,
        eligible_after_utc=config()["frozen_at_utc"],
    ) == []
    assert state["decision_evidence_backfill"][
        "attempted_at_utc"
    ] == first_attempted


def test_forward_score_requires_closed_cases_and_independent_dates(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(
        journal,
        record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"),
        record("EDDM", "2026-08-07", "2026-08-06T13:02:00Z"),
    )
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, closeouts("LIMC|2026-08-06", "EDDM|2026-08-07"))
    summary = report["forward"]["summary"]
    assert summary["officially_scored"] == 2
    assert summary["independent_local_dates"] == 2
    assert summary["wins"] == 2
    assert summary["hold_pnl_after_entry_costs_usd"] == 1.96
    assert summary["sample_complete"] is True
    assert summary["profit_proven"] is True
    assert report["promotion_status"] == "PROVEN"


def test_profit_cannot_be_proven_without_four_book_decision_evidence(
    tmp_path: Path,
):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    first = record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z")
    second = record("EDDM", "2026-08-07", "2026-08-06T13:02:00Z")
    write_journal(journal, first, second)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    state["first_selections"]["LIMC|2026-08-06"]["event"].pop(
        "decision_evidence"
    )
    report = score.build(
        config(),
        state,
        closeouts("LIMC|2026-08-06", "EDDM|2026-08-07"),
    )
    summary = report["forward"]["summary"]
    assert summary["sample_complete"] is True
    assert summary["decision_evidence_complete"] is False
    assert summary["profit_proven"] is False
    assert report["promotion_status"] == "NO_EVIDENCE"
    assert report["promotion_reason"] == (
        "forward_decision_evidence_incomplete"
    )


def test_malformed_event_does_not_crash_forward_integrity_check(tmp_path: Path):
    state = score.initial_state(config())
    source_record = record(
        "LIMC", "2026-08-06", "2026-08-06T13:01:00Z"
    )
    compact = score.compact_selection(
        source_record, source_record["selection_events"][0]
    )
    compact["event"] = "corrupted"
    state["first_selections"]["LIMC|2026-08-06"] = compact
    report = score.build(config(), state, {})
    assert report["status"] == "BROKEN"
    assert report["forward"]["summary"][
        "decision_evidence_no_evidence"
    ] == 1


def test_missing_official_closeout_is_retained_as_no_evidence(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(journal, record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"))
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, {"passports": {}})
    assert report["forward"]["summary"]["officially_scored"] == 0
    assert report["forward"]["summary"]["pending_or_no_evidence"] == 1
    assert report["forward"]["cases"][0]["score"]["status"] == "NO_EVIDENCE"
    assert report["negative_set_preserved"] is True
    assert report["winner_only_selection"] is False


def test_incremental_offsets_do_not_duplicate_first_selection(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(journal, record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"))
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    first_offset = state["file_offsets"][journal.name]
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record("LIMC", "2026-08-06", "2026-08-06T13:02:00Z")) + "\n")
    score.ingest(journal.parent, state)
    assert state["file_offsets"][journal.name] > first_offset
    assert len(state["first_selections"]) == 1
    assert state["first_selections"]["LIMC|2026-08-06"]["selected_at_utc"] == "2026-08-06T13:01:00Z"


def test_forward_formula_mismatch_is_broken(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    row = record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z")
    row["selection_events"][0]["single_monetary_shadow_selection"]["selection_formula"] = "changed"
    write_journal(journal, row)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, closeouts("LIMC|2026-08-06"))
    assert report["status"] == "BROKEN"
    assert report["promotion_status"] == "BROKEN"


def test_successor_formula_selection_is_quarantined_from_frozen_v1_epoch(
    tmp_path: Path,
):
    for index, formula in enumerate((
        "market_interval_run_aligned_normal_v2",
        "market_interval_exact_run_calibrated_normal_v3",
    )):
        journal = tmp_path / f"journal-{index}/decisions_2026-08-10.jsonl"
        row = record("KATL", "2026-08-10", "2026-08-10T12:09:09Z")
        row["atomic_probability_formula_version"] = formula
        write_journal(journal, row)
        state = score.initial_state(config())
        score.ingest(journal.parent, state)

        report = score.build(config(), state, {})

        assert report["status"] == "PROVEN"
        assert report["promotion_status"] == "NO_EVIDENCE"
        assert report["integrity_errors"] == []
        assert report["forward"]["summary"]["first_selection_cases"] == 0
        quarantine = report["formula_epoch_quarantine"]
        assert quarantine["count"] == 1
        assert quarantine["decision_influence"] is False
        assert quarantine["rows"][0]["key"] == "KATL|2026-08-10"
        assert quarantine["rows"][0]["reason"] == (
            "successor_probability_formula_requires_new_forward_epoch"
        )


def test_unknown_probability_formula_drift_remains_broken(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-10.jsonl"
    row = record("KATL", "2026-08-10", "2026-08-10T12:09:09Z")
    row["atomic_probability_formula_version"] = "unknown_formula"
    write_journal(journal, row)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)

    report = score.build(config(), state, {})

    assert report["status"] == "BROKEN"
    assert report["promotion_status"] == "BROKEN"
    assert report["integrity_errors"] == [
        "probability_formula_mismatch:KATL|2026-08-10"
    ]


def test_invalid_journal_line_remains_broken_after_offset_advances(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    journal.parent.mkdir(parents=True)
    journal.write_text("{invalid}\n", encoding="utf-8")
    state = score.initial_state(config())
    first_errors = score.ingest(journal.parent, state)
    second_errors = score.ingest(journal.parent, state)
    assert first_errors
    assert second_errors == first_errors
    report = score.build(config(), state, {}, errors=second_errors)
    assert report["status"] == "BROKEN"


def test_systemd_unit_is_shadow_only_and_resource_bounded():
    service = (ROOT / "deploy/systemd/weather-source-aligned-v12-forward-score.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-source-aligned-v12-forward-score.timer").read_text()
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=10%" in service
    assert "source_aligned_v12_forward_epoch.json" in service
    assert "observe_v12_replacement_economics.py" in service
    assert "v12_replacement_economics_observer_epoch.json" in service
    assert service.count("ExecStart=") == 2
    assert "orders" not in service.lower()
    assert "telegram" not in service.lower()
    assert "OnCalendar=" in timer
