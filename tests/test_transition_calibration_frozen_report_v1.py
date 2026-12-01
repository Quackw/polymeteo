from analysis.transition_calibration_frozen_report_v1 import build_frozen_checkpoint


def probability(identity, station, day, decision, full, simplified):
    return {
        "shadow_observation_id": identity,
        "status": "SCORED",
        "station": station,
        "market_date": day,
        "decision_at_utc": decision,
        "probability_outputs": [
            {"model_role": "FULL_CONTROL", "transition_probability_raw": full},
            {"model_role": "SIMPLIFIED_SHADOW", "transition_probability_raw": simplified},
        ],
    }


def outcome(identity, station, day, known, won):
    return {
        "shadow_observation_id": identity,
        "status": "LABELLED",
        "station": station,
        "market_date": day,
        "label_known_at_utc": known,
        "target_next_reached": won,
        "label_evidence": {"closeout_reason": "official"},
    }


def edge(identity, station, day, decision, received, full, simplified):
    return {
        "observation_id": f"edge-{identity}",
        "probability_observation_id": identity,
        "status": "ACCEPTED",
        "reason_code": "CAUSAL_EXECUTABLE_EDGE_PROVEN",
        "station": station,
        "station_local_date": day,
        "decision_at_utc": decision,
        "edge_observed_at_utc": received,
        "market": {"midpoint_reference_probability": "0.25"},
        "raw_edge": {"FULL_CONTROL": str(full - 0.3), "SIMPLIFIED_SHADOW": str(simplified - 0.3)},
    }


def eligibility(identity, station, day, entered, full=True, simplified=True):
    return {
        "eligibility_id": f"eligibility-{identity}",
        "probability_observation_id": identity,
        "status": "FROZEN",
        "station": station,
        "station_local_date": day,
        "earliest_shadow_execution_at_utc": entered,
        "research_quantity_shares": "6",
        "gross_cost": "1.8",
        "execution": {"vwap_per_1_payout": "0.3"},
        "raw_lines": {
            "FULL_CONTROL": {"eligible": full, "raw_edge": "0.4"},
            "SIMPLIFIED_SHADOW": {"eligible": simplified, "raw_edge": "0.35"},
        },
    }


def manifest():
    return {
        "schema_version": "transition_calibration_manifest_v1",
        "manifest_version": "test-v1",
        "calibration_method": {
            "iterations": 10, "learning_rate": 0.05, "l2": 0.01,
            "initial_slope": 1.0, "initial_intercept": 0.0, "probability_clip": 1e-9,
        },
        "uncertainty": {"bootstrap_replicates": 100, "bootstrap_seed": 7},
    }


def fee_contract():
    return {
        "schema_version": "transition_v2_execution_observation_contract_v1",
        "contract_id": "fee-v1",
        "status": "FROZEN_FORWARD_OBSERVATION_ONLY",
        "frozen_at_utc": "2026-08-01T00:00:00Z",
        "fee_rate": 0.05,
    }


def test_frozen_checkpoint_keeps_models_separate_and_has_no_economic_authority():
    probabilities = []
    outcomes = []
    edges = []
    eligibilities = []
    for index in range(21):
        day = f"2026-08-{index + 1:02d}"
        identity = f"obs-{index}"
        decision = f"{day}T10:00:00Z"
        known = f"{day}T20:00:00Z"
        won = index % 2 == 0
        probabilities.append(probability(identity, f"S{index:03d}", day, decision, 0.7, 0.65))
        outcomes.append(outcome(identity, f"S{index:03d}", day, known, won))
        edges.append(edge(identity, f"S{index:03d}", day, decision, f"{day}T10:01:00Z", 0.7, 0.65))
        eligibilities.append(eligibility(identity, f"S{index:03d}", day, f"{day}T10:01:00Z"))
    report = build_frozen_checkpoint(
        probabilities, outcomes, edges, eligibilities, [], manifest(), fee_contract(),
        dataset_cutoff_utc="2026-09-01T00:00:00Z",
        runtime_safety={"mutation_counters": {"orders": 0, "owners": 0}},
    )
    assert report["checkpoint_status"] == "READY_FOR_OPERATOR_REVIEW"
    assert report["shadow_hold_economics"]["alternatives_summed"] is False
    assert set(report["shadow_hold_economics"]["models"]) == {
        "FULL_CONTROL", "SIMPLIFIED_SHADOW",
    }
    assert report["safety"]["economic_authority"] is False
    assert report["runtime_safety"]["mutation_counters_all_zero"] is True
    assert report["coverage"]["shadow_economics_station_day_count"] == 21
    assert report["coverage"]["shadow_economics_calendar_date_count"] == 21
    assert "CURRENT_CAUSAL_EXECUTABLE_OFFICIAL_ECONOMICS_COVERS_ONLY_ONE_CALENDAR_DATE" not in report["limitations"]
    assert "PROFITABILITY_NOT_PROVEN_BELOW_20_CAUSAL_EXECUTABLE_OFFICIAL_STATION_DAYS" not in report["limitations"]


def test_future_outcome_and_pre_fee_rows_do_not_enter_economics():
    probabilities = [probability("a", "TEST", "2026-08-02", "2026-08-02T10:00:00Z", 0.7, 0.6)]
    outcomes = [outcome("a", "TEST", "2026-08-02", "2026-08-04T20:00:00Z", True)]
    report = build_frozen_checkpoint(
        probabilities, outcomes, [], [eligibility("a", "TEST", "2026-08-02", "2026-07-31T10:01:00Z")],
        [], manifest(), fee_contract(), dataset_cutoff_utc="2026-08-03T00:00:00Z",
        runtime_safety={"mutation_counters": {"orders": 0}},
    )
    assert report["coverage"]["official_evaluation_row_count"] == 0
    assert (
        report["shadow_hold_economics"]["models"]["FULL_CONTROL"]
        ["all_unique_transition_attempts"]["hypothetical_entry_count"]
    ) == 0
    assert report["checkpoint_status"] == "WAIT_FOR_EVIDENCE"


def test_missing_exact_market_never_creates_market_metric():
    probabilities = [probability("a", "TEST", "2026-08-02", "2026-08-02T10:00:00Z", 0.7, 0.6)]
    outcomes = [outcome("a", "TEST", "2026-08-02", "2026-08-02T20:00:00Z", True)]
    report = build_frozen_checkpoint(
        probabilities, outcomes, [], [], [], manifest(), fee_contract(),
        dataset_cutoff_utc="2026-08-03T00:00:00Z",
        runtime_safety={"mutation_counters": {"orders": 0}},
    )
    assert report["coverage"]["causal_market_official_row_count"] == 0
    assert report["market_comparable_cohort"] == {}
    assert report["edge"]["no_future_book_fallback"] is True


def test_revision_after_cutoff_does_not_hide_valid_earlier_edge_revision():
    probabilities = [probability("a", "TEST", "2026-08-02", "2026-08-02T10:00:00Z", 0.7, 0.6)]
    outcomes = [outcome("a", "TEST", "2026-08-02", "2026-08-02T20:00:00Z", True)]
    earlier = edge("a", "TEST", "2026-08-02", "2026-08-02T10:00:00Z", "2026-08-02T10:01:00Z", 0.7, 0.6)
    later = dict(earlier)
    later["edge_observed_at_utc"] = "2026-08-04T10:01:00Z"
    later["status"] = "REJECTED"
    report = build_frozen_checkpoint(
        probabilities, outcomes, [earlier, later], [], [], manifest(), fee_contract(),
        dataset_cutoff_utc="2026-08-03T00:00:00Z",
        runtime_safety={"mutation_counters": {"orders": 0}},
    )
    assert report["coverage"]["accepted_edge_count"] == 1
    assert report["coverage"]["causal_market_official_row_count"] == 1


def test_economics_deduplicates_observation_and_exposes_non_overlapping_station_day_line():
    probabilities = [
        probability("a", "TEST", "2026-08-02", "2026-08-02T10:00:00Z", 0.7, 0.6),
        probability("b", "TEST", "2026-08-02", "2026-08-02T11:00:00Z", 0.7, 0.6),
    ]
    outcomes = [
        outcome("a", "TEST", "2026-08-02", "2026-08-02T20:00:00Z", True),
        outcome("b", "TEST", "2026-08-02", "2026-08-02T20:00:00Z", False),
    ]
    duplicate_a = eligibility("a", "TEST", "2026-08-02", "2026-08-02T10:01:00Z")
    duplicate_a["eligibility_id"] = "eligibility-a-second-capture"
    rows = [
        eligibility("a", "TEST", "2026-08-02", "2026-08-02T10:01:00Z"),
        duplicate_a,
        eligibility("b", "TEST", "2026-08-02", "2026-08-02T11:01:00Z"),
    ]
    report = build_frozen_checkpoint(
        probabilities, outcomes, [], rows, [], manifest(), fee_contract(),
        dataset_cutoff_utc="2026-08-03T00:00:00Z",
        runtime_safety={"mutation_counters": {"orders": 0}},
    )
    economics = report["shadow_hold_economics"]["models"]["FULL_CONTROL"]
    assert economics["all_unique_transition_attempts"]["hypothetical_entry_count"] == 2
    assert economics["one_first_eligible_transition_per_station_day"]["hypothetical_entry_count"] == 1
    assert economics["one_first_eligible_transition_per_station_day"]["wins"] == 1
    assert report["coverage"]["shadow_economics_station_day_count"] == 1
    assert report["coverage"]["shadow_economics_calendar_date_count"] == 1
    assert "CURRENT_CAUSAL_EXECUTABLE_OFFICIAL_ECONOMICS_COVERS_ONLY_ONE_CALENDAR_DATE" in report["limitations"]
    assert "PROFITABILITY_NOT_PROVEN_BELOW_20_CAUSAL_EXECUTABLE_OFFICIAL_STATION_DAYS" in report["limitations"]
