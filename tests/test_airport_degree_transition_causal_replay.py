from __future__ import annotations

import json

import work.replay_airport_degree_transition_shadow_v1 as replay_module

from work.replay_airport_degree_transition_shadow_v1 import (
    atomic_export_manifest_provenance,
    causal_timing_at,
    expected_cases_from_readiness,
    is_atomic_snapshot,
    monetary_rejection_reasons,
    read_timing_history,
    replay,
    snapshot_cases,
    snapshot_set_provenance,
    timing_input_provenance,
)


def test_atomic_export_manifest_proves_exact_causal_source_files(tmp_path):
    manifest = {
        "schema_version": "screenshot18_causal_replay_inputs_v3",
        "input_provenance": {
            "readiness": {"status": "PROVEN", "sha256": "r" * 64},
            "archives": [{"status": "PROVEN", "sha256": "a" * 64}],
            "wu_snapshots": [{"status": "PROVEN", "sha256": "w" * 64}],
            "model_histories": [],
        },
        "allowed_cases": [{
            "case": "KATL|2026-07-30",
            "source_mode": "strict_settlement_aligned",
        }],
        "negative_set_preserved": True,
        "settlement_used_at_decision_time": False,
        "official_final_used_at_decision_time": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))

    proof = atomic_export_manifest_provenance(tmp_path)

    assert proof["status"] == "PROVEN"
    assert proof["source_input_provenance_status"] == "PROVEN"
    assert proof["archive_proven_count"] == 1
    assert proof["wu_snapshot_proven_count"] == 1


def test_atomic_export_manifest_missing_is_explicit_no_evidence(tmp_path):
    proof = atomic_export_manifest_provenance(tmp_path)

    assert proof["status"] == "NO_EVIDENCE"
    assert proof["source_input_provenance_status"] == "NO_EVIDENCE"


def test_causal_timing_never_uses_future_publication_or_source_cutoff():
    timing = {"rows": [
        {
            "station": "KATL", "local_date": "2026-07-30",
            "as_of_utc": "2026-07-30T14:00:00Z",
            "source_cutoff_utc": "2026-07-30T13:59:00Z",
            "phase": "BEFORE_EXPECTED_WINDOW",
        },
        {
            "station": "KATL", "local_date": "2026-07-30",
            "as_of_utc": "2026-07-30T15:00:00Z",
            "source_cutoff_utc": "2026-07-30T14:59:00Z",
            "phase": "EXPECTED_PEAK_WINDOW",
        },
        {
            "station": "KLAX", "local_date": "2026-07-30",
            "as_of_utc": "2026-07-30T14:10:00Z",
            "source_cutoff_utc": "2026-07-30T14:30:00Z",
            "phase": "BROKEN_FUTURE_SOURCE",
        },
    ]}

    result = causal_timing_at(timing, "2026-07-30T14:30:00Z")["rows"]

    assert len(result) == 1
    assert result[0]["station"] == "KATL"
    assert result[0]["phase"] == "BEFORE_EXPECTED_WINDOW"


def test_timing_history_streams_only_requested_station_days(tmp_path):
    path = tmp_path / "journal.jsonl"
    rows = [
        {"station": "KATL", "local_date": "2026-07-30", "as_of_utc": "2026-07-30T14:00:00Z"},
        {"station": "KLAX", "local_date": "2026-07-30", "as_of_utc": "2026-07-30T14:00:00Z"},
        {"station": "KATL", "local_date": "2026-07-31", "as_of_utc": "2026-07-31T14:00:00Z"},
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    result = read_timing_history(path, {("KATL", "2026-07-30")})

    assert result["rows"] == [rows[0]]


def test_timing_provenance_distinguishes_state_from_immutable_journal(tmp_path):
    state = tmp_path / "state.json"
    journal = tmp_path / "journal.jsonl"
    state.write_text(json.dumps({"rows": []}))
    journal.write_text(json.dumps({
        "station": "KSFO", "local_date": "2026-07-30",
        "as_of_utc": "2026-07-30T18:00:00Z",
    }) + "\n")

    state_proof = timing_input_provenance(state, read_timing_history(state))
    journal_proof = timing_input_provenance(journal, read_timing_history(journal))

    assert state_proof["format"] == "state_json"
    assert state_proof["loaded_row_count"] == 0
    assert journal_proof["format"] == "journal_jsonl"
    assert journal_proof["loaded_row_count"] == 1
    assert state_proof["sha256"] != journal_proof["sha256"]


def test_snapshot_set_provenance_changes_with_snapshot_content(tmp_path):
    snapshot = tmp_path / "one.json"
    snapshot.write_text('{"capture_generation_id":"g1"}')
    first = snapshot_set_provenance([snapshot], tmp_path)
    snapshot.write_text('{"capture_generation_id":"g2"}')
    second = snapshot_set_provenance([snapshot], tmp_path)

    assert first["status"] == "PROVEN"
    assert first["snapshot_count"] == 1
    assert first["sha256"] != second["sha256"]


def test_snapshot_cases_reads_only_valid_station_dates(tmp_path):
    path = tmp_path / "atomic.json"
    path.write_text(json.dumps({
        "events": [
            {"icao": "katl", "local_date": "2026-07-30"},
            {"icao": "", "local_date": "2026-07-30"},
        ]
    }))

    assert snapshot_cases([path]) == {("KATL", "2026-07-30")}


def test_atomic_snapshot_filter_rejects_manifest_but_accepts_legacy_fixture():
    assert not is_atomic_snapshot({"schema_version": "manifest_v1", "events": []})
    assert is_atomic_snapshot({
        "capture_generation_id": "g1",
        "captured_at_utc": "2026-07-30T14:00:00Z",
        "events": [],
    })


def test_monetary_rejection_reasons_are_explicit_and_deduplicated():
    event = {"strategy_candidates": [
        {"monetary_shadow_contract": {
            "status": "OBSERVATION_ONLY",
            "reasons": ["probability_surface_not_calibrated", "missing_bid"],
        }},
        {"monetary_shadow_contract": {
            "status": "OBSERVATION_ONLY",
            "reasons": ["probability_surface_not_calibrated"],
        }},
        {"monetary_shadow_contract": {"status": "ELIGIBLE", "reasons": []}},
    ]}

    assert monetary_rejection_reasons(event) == [
        "missing_bid", "probability_surface_not_calibrated",
    ]


def test_expected_cases_preserve_no_evidence_control_rows():
    result = expected_cases_from_readiness({"rows": [
        {
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
            "same_generation_replay_ready_generations": 4,
        },
        {
            "station": "HKO", "local_date": "2026-07-31",
            "causal_replay_readiness_status": "NO_EVIDENCE",
            "missing_evidence": ["causal_station_source_at_decision_time"],
        },
    ]})

    assert result[("KATL", "2026-07-30")]["status"] == "PROVEN"
    assert result[("HKO", "2026-07-31")] == {
        "status": "NO_EVIDENCE",
        "missing_evidence": ["causal_station_source_at_decision_time"],
        "same_generation_replay_ready_generations": 0,
    }


def test_expected_cases_can_read_operational_diagnostic_lane():
    result = expected_cases_from_readiness(
        {"rows": [{
            "station": "OPKC",
            "local_date": "2026-07-31",
            "causal_replay_readiness_status": "NO_EVIDENCE",
            "operational_diagnostic_replay_status": "PROVEN",
            "operational_diagnostic_same_generation_ready_generations": 7,
            "operational_diagnostic_missing_evidence": [],
        }]},
        mode="operational-diagnostic",
    )

    assert result[("OPKC", "2026-07-31")] == {
        "status": "PROVEN",
        "missing_evidence": [],
        "same_generation_replay_ready_generations": 7,
    }


def test_replay_report_keeps_expected_case_without_snapshot():
    report = replay(
        [], {"rows": []}, stake_usd=1.0, fee_rate=0.05,
        expected_cases={
            ("HKO", "2026-07-31"): {
                "status": "NO_EVIDENCE",
                "missing_evidence": ["causal_station_source_at_decision_time"],
            }
        },
    )

    assert report["case_count"] == 1
    assert report["snapshot_case_count"] == 0
    assert report["causal_input_no_evidence_cases"] == 1
    assert report["case_results"][0]["icao"] == "HKO"
    assert report["case_results"][0]["causal_snapshot_count"] == 0


def test_replay_reports_official_result_without_fabricating_a_position():
    report = replay(
        [], {"rows": []}, stake_usd=1.0, fee_rate=0.05,
        expected_cases={
            ("EHAM", "2026-08-03"): {
                "status": "NO_EVIDENCE",
                "missing_evidence": ["same_generation_weather_model_books"],
            }
        },
        official_weather_closeouts={"passports": {
            "EHAM|2026-08-03": {
                "status": "PROVEN",
                "official_daily_max_c": 31.0,
                "passport_sha256": "abc",
                "market_settlement_reconciliation": {
                    "status": "PROVEN",
                    "official_market_bucket": "31",
                    "official_market_bucket_contract": "31",
                    "official_source_bucket": "31",
                },
            }
        }},
    )

    case = report["case_results"][0]
    assert case["official_weather_final_status"] == "PROVEN"
    assert case["official_weather_final_c"] == 31.0
    assert case["official_market_settlement_status"] == "PROVEN"
    assert case["official_market_bucket"] == "31"
    assert case["official_market_bucket_contract"] == "31"
    assert case["selected_position_status"] == "NO_EVIDENCE"
    assert case["paper_pnl_status"] == "NO_EVIDENCE"


def test_replay_separates_repeated_selection_from_actual_money_movement(
    tmp_path, monkeypatch,
):
    paths = []
    for index, captured in enumerate(
        ("2026-07-31T03:15:00Z", "2026-07-31T03:20:00Z"), start=1
    ):
        path = tmp_path / f"{index}.json"
        path.write_text(json.dumps({
            "capture_generation_id": f"g{index}",
            "captured_at_utc": captured,
            "events": [{"icao": "RKPK", "local_date": "2026-07-31"}],
        }))
        paths.append(path)

    calls = {"count": 0}

    def fake_build_payload(atomic, timing, state, **kwargs):
        calls["count"] += 1
        action = "OPEN" if calls["count"] == 1 else "HOLD"
        event = {
            "icao": "RKPK", "city": "Busan", "local_date": "2026-07-31",
            "capture_generation_id": atomic["capture_generation_id"],
            "source_status": "complete", "selection_status": "selected",
            "single_monetary_shadow_selection": {
                "strategy": "PRE_HIT_NEXT_YES", "role": "higher_step_1_yes",
            },
            "timing_evidence": {"status": "causal_available"},
            "strategy_observations": {}, "strategy_candidates": [], "weather": {},
        }
        next_state = {
            "active_positions": {}, "closed_positions": {},
            "cash_usd": 1.0, "realized_pnl_usd": 0.0,
        }
        return {
            "events": [event],
            "portfolio_actions": [{
                "exposure_key": "RKPK|2026-07-31", "action": action,
            }],
        }, next_state

    monkeypatch.setattr(replay_module, "build_payload", fake_build_payload)
    monkeypatch.setattr(
        replay_module, "build_health",
        lambda payload, state: {"overall_status": "PROVEN"},
    )
    monkeypatch.setattr(
        replay_module, "apply_official_settlements", lambda *args, **kwargs: {},
    )
    monkeypatch.setattr(
        replay_module, "attach_official_weather_to_closed_positions",
        lambda *args, **kwargs: None,
    )

    report = replay_module.replay(
        paths, {"rows": []}, stake_usd=1.0, fee_rate=0.05,
    )

    assert report["selection_status_counts"] == {"selected": 2}
    assert report["portfolio_action_counts"] == {"HOLD": 1, "OPEN": 1}
    assert report["money_movement_count"] == 1
    assert report["money_movement_counts_by_case"] == {
        "RKPK|2026-07-31": 1,
    }
    assert report["case_results"][0]["money_movement_count"] == 1
