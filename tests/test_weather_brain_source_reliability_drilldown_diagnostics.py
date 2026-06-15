from __future__ import annotations

from scripts import weather_brain_source_reliability_drilldown_board as board


def test_observed_source_split_detail_normalizes_f_bucket_and_prefers_exact_source() -> None:
    detail = board.observed_source_split_detail(
        {
            "metar_observed_temp_c": 20.0,
            "wu_observed_temp_c": 21.0,
            "pws_observed_temp_c": 22.2,
            "day_max_c": 22.3,
            "actual_bucket": 72,
            "actual_bucket_unit": "F",
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
            "pws_metar_delta_c": 2.2,
        }
    )

    assert detail["actual_bucket_unit"] == "F"
    assert detail["actual_bucket_c"] == 22.22
    assert detail["observed_source_exact_match_sources"] == ["pws"]
    assert detail["observed_source_preferred_source"] == "pws"
    assert "metar" in detail["observed_source_deweight_candidates"]
    assert "actual_bucket_unit_normalized" in detail["observed_source_split_tags"]
    assert "pws_matches_actual_bucket" in detail["observed_source_split_tags"]
    assert detail["observed_source_split_decision"] == "single_observed_source_matches_truth"
    assert "low_source_consistency" in detail["observed_source_split_tags"]
    assert detail["observed_source_split_sample_state"] == "current_snapshot_only"


def test_root_cause_records_taf_bypass_only_when_registry_allows_it() -> None:
    root, action = board.root_cause(
        source_row={"issues": "taf_missing"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 3},
        settlement_status="ok",
        settlement_issues=[],
        source_registry_row={"taf_context_policy": "support_only_optional"},
    )

    assert root == "taf_context_bypass_recorded"
    assert "support-only TAF bypass" in action

    hard_root, hard_action = board.root_cause(
        source_row={"issues": "taf_missing"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 3},
        settlement_status="ok",
        settlement_issues=[],
        source_registry_row={},
    )

    assert hard_root == "taf_missing"
    assert "restore or confirm missing TAF" in hard_action


def test_root_cause_routes_observed_divergence_before_generic_low_reliability() -> None:
    root, action = board.root_cause(
        source_row={"source_flags": "wu_metar_divergence"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 5},
        settlement_status="ok",
        settlement_issues=[],
    )

    assert root == "observed_source_preference_conflict"
    assert "durable observed-source preference" in action


def test_resolution_detail_keeps_nowcast_source_split_hard_and_non_auto() -> None:
    detail = board.resolution_detail(
        root_cause_name="nowcast_conflict",
        detail={
            "observed_source_split_class": "primary_metar_cold_backup_supports_daymax",
            "observed_source_split_tags": ["primary_metar_cold_vs_backups"],
            "source_reliability_sample_size": 12,
        },
    )

    assert detail["resolution_class"] == "observed_source_split_replay_required"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_hard_or_suppressed_until_observed_source_split_is_resolved"
    assert "METAR/WU/PWS split replay" in detail["minimum_evidence_target"]


def test_resolution_detail_routes_taf_conflict_into_observed_source_split_replay() -> None:
    detail = board.resolution_detail(
        root_cause_name="taf_conflict",
        detail={
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_split_tags": ["low_observation_trust", "wu_matches_daymax"],
            "source_reliability_sample_size": 11,
        },
    )

    assert detail["resolution_class"] == "observed_source_split_replay_required"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_hard_or_suppressed_until_observed_source_split_is_resolved"
    assert "noisy source" in detail["minimum_evidence_target"]


def test_resolution_detail_routes_taf_conflict_into_source_preference_review_when_durable() -> None:
    detail = board.resolution_detail(
        root_cause_name="taf_conflict",
        detail={
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_split_tags": ["low_observation_trust", "wu_matches_daymax"],
            "observed_source_split_decision": "multiple_observed_sources_match_truth",
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
            "observed_source_split_durable_rows_to_resolution": 0,
        },
    )

    assert detail["resolution_class"] == "source_preference_review_ready"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert "wu has durable observed-source support" in detail["minimum_evidence_target"]


def test_source_detail_for_nowcast_conflict_preserves_suppression_conditions() -> None:
    detail = board.source_detail(
        source_row={"source_flags": "nowcast_conflict", "freshest_source": "metar"},
        response_row={
            "source_flags": "pws_metar_divergence",
            "metar_observed_temp_c": 20.0,
            "wu_observed_temp_c": 21.0,
            "pws_observed_temp_c": 22.2,
            "actual_bucket": 72,
            "unit": "F",
            "pws_metar_delta_c": 2.2,
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
        },
        conflict_row={},
        root_cause_name="nowcast_conflict",
        tg_row={"row_state": "suppressed"},
        source_registry_row={"source_role": "primary", "taf_context_policy": "required"},
    )

    assert detail["data_gap_type"] == "nowcast_vs_observed_conflict"
    assert detail["promotion_safety_state"] == "blocked_until_nowcast_matches_observed_heating"
    assert "candidate has real market price, not defaulted price" in detail["unblock_conditions"]
    assert detail["tg_row_state"] == "suppressed"
    assert detail["source_role"] == "primary"
    assert detail["observed_source_preferred_source"] == "pws"


def test_lane_exposure_marks_active_tg_source_blocker_as_p0_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[],
        strict_rows=[{"blockers": []}],
        tg_row={"row_state": "telegram_candidate", "blockers": [{"blocker": "source_conflict"}]},
    )

    assert detail["current_lane_exposure_state"] == "telegram_candidate_exposed"
    assert detail["active_lane_exposure"] is True
    assert detail["source_alert_scope"] == "active_lane_source_blocker"
    assert detail["strict_signal_row_count"] == 1
    assert detail["telegram_blockers_seen"] == ["source_conflict"]


def test_lane_exposure_keeps_preheat_as_timing_block_not_active_source_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[{"paper_permission": "blocked_by_signal_state", "paper_timing_label": "preheat_wait"}],
        strict_rows=[{"blockers": ["late_timing_window"], "paper_timing_label": "preheat_wait"}],
        tg_row={"row_state": "suppressed"},
        city_timing_row={"timing_status": "preheat_wait", "recommended_action": "wait_for_entry_window"},
    )

    assert detail["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert detail["active_lane_exposure"] is False
    assert detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert detail["city_timing_blocks_active_exposure"] is True
    assert detail["paper_timing_labels_seen"] == ["preheat_wait"]


def test_lane_exposure_does_not_treat_trial_rows_as_active_supported_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[
            {
                "paper_permission": "paper_trial_weather_supported",
                "paper_outcome": "paper_pending_truth",
                "paper_timing_label": "watch_only",
            }
        ],
        strict_rows=[],
        tg_row={"row_state": "observe_blocked"},
    )

    assert detail["current_lane_exposure_state"] == "paper_blocked_by_signal_or_timing"
    assert detail["active_lane_exposure"] is False
    assert detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"


def test_nowcast_repair_routes_coherent_observed_support_to_direct_replay() -> None:
    detail = board.nowcast_repair_detail(
        {
            "fastest_source": "wu",
            "freshest_age_min": 3,
            "metar_age_min": 5,
            "wu_metar_delta_c": 0.3,
            "pws_metar_delta_c": 0.4,
            "source_consistency_score": 0.92,
            "pws_support_rate": 0.8,
            "pws_metar_divergence_rate": 0.1,
            "nearby_support_rate": 0.9,
        }
    )

    assert detail["nowcast_repair_class"] == "direct_nowcast_vs_observed_replay"
    assert detail["nowcast_repair_tags"] == ["coherent_observed_support"]
    assert "coherent WU/METAR/PWS observed trace" in detail["next_nowcast_repair_step"]


def test_nowcast_repair_requires_observed_refresh_for_stale_primary_support() -> None:
    detail = board.nowcast_repair_detail(
        {
            "source_flags": ["stale_metar"],
            "fastest_source": "metar",
            "freshest_age_min": 35,
            "metar_age_min": 35,
            "wu_metar_delta_c": 2.4,
            "source_consistency_score": 0.5,
        }
    )

    assert detail["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert "stale_observed_support" in detail["nowcast_repair_tags"]
    assert "refresh observed support" in detail["next_nowcast_repair_step"]


def test_observed_source_split_durable_detail_collects_more_samples_before_resolution() -> None:
    detail = board.observed_source_split_durable_detail(
        icao="KBKF",
        journal_payload={
            "samples": [
                {
                    "icao": "KBKF",
                    "recorded_at_utc": "2026-06-09T10:00:00Z",
                    "observed_source_exact_match_sources": ["wu"],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_errors_c": {"wu": 0.2, "metar": 2.0},
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "sample_key": "a",
                }
            ]
        },
        journal_path=None,
    )

    assert detail["observed_source_split_durable_sample_count"] == 1
    assert detail["observed_source_split_durable_rows_to_resolution"] == 2
    assert detail["observed_source_durable_decision"] == "collect_more_source_split_samples"
    assert detail["observed_source_split_journal_state"] == "current_payload_only"


def test_observed_source_split_durable_detail_marks_preferred_source_review_only() -> None:
    samples = []
    for index in range(3):
        samples.append(
            {
                "icao": "KBKF",
                "recorded_at_utc": f"2026-06-09T1{index}:00:00Z",
                "observed_source_exact_match_sources": ["wu"],
                "observed_source_closest_sources": ["wu"],
                "observed_source_errors_c": {"wu": 0.2, "metar": 1.8, "pws": 1.6},
                "observed_source_split_decision": "single_observed_source_matches_truth",
                "sample_key": f"sample-{index}",
            }
        )

    detail = board.observed_source_split_durable_detail(
        icao="KBKF",
        journal_payload={"samples": samples},
        journal_path=board.SOURCE_SPLIT_JOURNAL_JSON,
    )

    assert detail["observed_source_split_durable_sample_count"] == 3
    assert detail["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert detail["observed_source_durable_preferred_source"] == "wu"
    assert detail["observed_source_durable_deweight_candidates"] == ["metar", "pws"]
    assert detail["observed_source_split_journal_state"] == "durable_journal_active"


def test_add_source_split_sample_retains_latest_rows_not_lexicographic_tail() -> None:
    journal = {"samples": []}
    for index in range(500):
        assert board.add_source_split_sample(
            journal,
            {
                "sample_key": f"seed-{index}",
                "icao": "ZZZZ",
                "local_date": "2026-06-10",
                "recorded_at_utc": f"2026-06-10T10:{index // 60:02d}:{index % 60:02d}Z",
            },
        )

    assert board.add_source_split_sample(
        journal,
        {
            "sample_key": "sbgr-latest",
            "icao": "SBGR",
            "local_date": "2026-06-12",
            "recorded_at_utc": "2026-06-12T13:30:00Z",
        },
    )

    samples = journal["samples"]
    assert len(samples) == 500
    sample_keys = {sample["sample_key"] for sample in samples}
    assert "sbgr-latest" in sample_keys
    assert "seed-0" not in sample_keys


def test_hard_source_diagnostic_returns_empty_detail_for_non_hard_source() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=False,
        root_cause_name="nowcast_conflict",
        detail={"source_flags": ["nowcast_conflict"]},
    )

    assert detail == {
        "hard_source_diagnostic_class": None,
        "hard_source_diagnostic_components": [],
        "hard_source_operator_reason": None,
    }


def test_hard_source_diagnostic_keeps_observed_source_review_only() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="observed_source_preference_conflict",
        detail={
            "source_flags": ["wu_metar_divergence", "pws_metar_divergence"],
            "wu_metar_delta_c": 2.4,
            "pws_metar_delta_c": 2.1,
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert detail["hard_source_diagnostic_components"] == [
        "high_pws_metar_delta",
        "high_wu_metar_delta",
        "low_source_consistency",
        "pws_metar_divergence",
        "wu_metar_divergence",
    ]
    assert "operator-review evidence only" in detail["hard_source_operator_reason"]


def test_hard_source_diagnostic_marks_taf_conflict_as_observed_source_split_when_low_trust() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="taf_conflict",
        detail={
            "source_flags": ["nowcast_conflict", "taf_conflict", "stale_metar"],
            "source_consistency_score": 0.82,
            "observation_trust_score": 0.3,
            "observed_source_split_class": "observed_sources_coherent_low_trust",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_split_conflict"
    assert "choose or deweight the noisy source" in detail["hard_source_operator_reason"]


def test_hard_source_diagnostic_marks_taf_conflict_review_only_when_durable_source_preference_ready() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="taf_conflict",
        detail={
            "source_flags": ["nowcast_conflict", "taf_conflict", "stale_metar"],
            "source_consistency_score": 0.82,
            "observation_trust_score": 0.3,
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert "operator-review evidence only" in detail["hard_source_operator_reason"]
