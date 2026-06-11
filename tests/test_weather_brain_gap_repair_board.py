from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_gap_repair_board_fixtures import brain_row, build

def test_gap_repair_prioritizes_source_block_as_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RKPK",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                confidence=0,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert "source_blocks_brain" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_or_clear_source_before_model_judgment"


def test_gap_repair_names_taf_conflict_source_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KBKF",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                core_confidence="core_blocked_source",
                temperature_core_source_response_issues="weak_source_grade_D_live_block|source_conflict|taf_conflict_advisory|preview_blocked",
                confidence=27,
            )
        ],
        heat_rows=[{"icao": "KBKF", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "taf_conflict_blocks_brain" in row["brain_gaps"]
    assert "source_blocks_brain" not in row["brain_gaps"]
    assert row["primary_repair"] == "resolve_taf_conflict_against_observed_heating_path"


def test_gap_repair_names_taf_conflict_from_source_flags(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KBKF",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                core_confidence="core_blocked_source",
                temperature_core_source_response_issues="weak_source_grade_D_live_block|source_conflict|preview_blocked",
                temperature_core_source_response_flags="consensus_sparse_support|stale_metar|taf_conflict",
                confidence=27,
            )
        ],
        heat_rows=[{"icao": "KBKF", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert "taf_conflict_blocks_brain" in row["brain_gaps"]
    assert row["primary_repair"] == "resolve_taf_conflict_against_observed_heating_path"


def test_gap_repair_names_taf_plus_observed_source_divergence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                core_confidence="core_blocked_source",
                temperature_core_source_conflict_class="hard_source_conflict",
                temperature_core_source_response_issues="weak_source_grade_D_live_block|source_conflict|closeout_mode_active|preview_blocked",
                temperature_core_source_response_flags="closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|taf_conflict|wu_metar_divergence",
                confidence=20,
            )
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
        truth_rows=[{"icao": "ZBAA", "detected_at_utc": "2026-06-09T08:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "taf_observed_source_divergence_blocks_brain" in row["brain_gaps"]
    assert "taf_conflict_blocks_brain" not in row["brain_gaps"]
    assert row["primary_repair"] == "reconcile_taf_metar_wu_pws_against_active_bucket_truth"


def test_gap_repair_names_missing_taf_context_before_generic_source_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KBKF",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                core_confidence="core_blocked_source",
                temperature_core_source_conflict_class="hard_source_conflict",
                temperature_core_source_response_issues="weak_source_grade_D_live_block|source_conflict|preview_blocked",
                temperature_core_source_response_flags="consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing|wu_metar_soft_divergence",
                confidence=5,
            )
        ],
        heat_rows=[{"icao": "KBKF", "heating_path": "peak_locked"}],
        truth_rows=[{"icao": "KBKF", "detected_at_utc": "2026-06-09T07:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "taf_context_missing_blocks_brain" in row["brain_gaps"]
    assert "nowcast_or_source_conflict_blocks_brain" not in row["brain_gaps"]
    assert row["primary_repair"] == "restore_taf_or_record_city_level_multisource_bypass"


def test_gap_repair_uses_normalized_source_conflict_class(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "CYYZ",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                core_confidence="core_blocked_source",
                temperature_core_source_response_issues="preview_blocked",
                temperature_core_source_conflict_class="candidate_for_advisory_downgrade",
                confidence=22,
            )
        ],
        heat_rows=[{"icao": "CYYZ", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert "nowcast_or_source_conflict_blocks_brain" in row["brain_gaps"]
    assert row["primary_repair"] == "resolve_nowcast_or_source_conflict_before_bucket_judgment"


def test_gap_repair_demotes_temperature_core_watch_advisory_source_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "OEJN",
                brain_verdict="brain_blocked_source",
                source_trust="high_weather_trust",
                core_confidence="core_blocked_source",
                temperature_core_verdict="watch",
                temperature_core_source_conflict_class="advisory_nowcast_conflict",
                temperature_core_source_response_issues="nowcast_conflict_advisory|preview_blocked",
                confidence=12,
            )
        ],
        heat_rows=[{"icao": "OEJN", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "OEJN", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "source_advisory_watch" in row["brain_gaps"]
    assert "nowcast_or_source_conflict_blocks_brain" not in row["brain_gaps"]
    assert row["primary_repair"] == "validate_source_advisory_against_next_truth"


def test_gap_repair_demotes_late_context_source_watch_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZSQD",
                brain_verdict="brain_late_context",
                source_trust="source_repair_required",
                core_confidence="core_blocked_source",
                temperature_core_source_conflict_class="late_context_conflict_watch",
                temperature_core_source_response_issues="late_context_conflict_advisory|closeout_mode_active|forecast_above_daymax_post_peak_edge|preview_blocked",
                heating_path="peak_locked",
                confidence=0,
            )
        ],
        heat_rows=[{"icao": "ZSQD", "heating_path": "peak_locked"}],
        truth_rows=[{"icao": "ZSQD", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "nowcast_or_source_conflict_blocks_brain" not in row["brain_gaps"]
    assert "source_blocks_brain" not in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_demotes_taf_conflict_when_rulebook_keeps_observed_bucket_visible(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KBKF",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                core_confidence="core_blocked_source",
                temperature_core_source_response_issues="weak_source_grade_D_live_block|source_conflict|preview_blocked",
                temperature_core_source_response_flags="consensus_sparse_support|stale_metar|taf_conflict",
                applicable_rule_ids=["taf_vs_observed_heating_path"],
                rulebook_reasoning_rules=["taf_vs_observed_heating_path"],
                runner_up_buckets=[
                    {"bucket": 85, "probability": 0.24},
                    {"bucket": 88, "source": "observed_heating_path", "rule_id": "taf_vs_observed_heating_path"},
                ],
                confidence=27,
            )
        ],
        weather_rows=[
            {
                "icao": "KBKF",
                "weather_trust_verdict": "weather_context_watch",
                "weather_impact": "weather_neutral_or_mixed",
            }
        ],
        heat_rows=[{"icao": "KBKF", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "KBKF", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "taf_conflict_mitigated_by_observed_heating_rule" in row["brain_gaps"]
    assert "taf_conflict_blocks_brain" not in row["brain_gaps"]
    assert "validate_taf_rule_against_next_truth" in row["repair_actions"]


def test_gap_repair_marks_broad_surface_as_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "LIMC",
                brain_verdict="brain_uncertain",
                bucket_risk="broad_bucket_risk",
                source_trust="low_or_watch_weather_trust",
                confidence=21,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "surface_too_broad" in row["brain_gaps"]


def test_gap_repair_demotes_role_explained_watchable_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "FACT",
                brain_verdict="brain_late_context",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_watchable",
                surface_width=4,
                best_probability=0.428389,
                runner_up_buckets=[
                    {"bucket": 17, "probability": 0.234819, "roles": ["current_trace"], "support": ["temperature_trace"]},
                    {
                        "bucket": 19,
                        "probability": 0.234819,
                        "roles": ["next_threshold"],
                        "support": ["heating_path_threshold", "late_upper_neighbor_caution"],
                    },
                ],
                primary_bucket_role={
                    "bucket": 18,
                    "roles": ["observed_day_max", "forecast_target"],
                    "support": ["temperature_trace", "model_tmax"],
                },
                heating_path="peak_locked",
                source_trust="late_context_only",
            )
        ],
        truth_rows=[{"icao": "FACT", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
        heat_rows=[{"icao": "FACT", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "surface_too_broad" not in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]
    assert "pending_truth" in row["brain_gaps"]


def test_gap_repair_keeps_neighbor_blur_p1_even_with_roles(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EFHK",
                brain_verdict="brain_late_context",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=4,
                best_probability=0.345764,
                runner_up_buckets=[
                    {"bucket": 23, "probability": 0.276611, "roles": ["forecast_target"], "support": ["model_tmax"]},
                    {"bucket": 25, "probability": 0.188096, "roles": ["next_threshold"], "support": ["late_upper_neighbor_caution"]},
                ],
                primary_bucket_role={"bucket": 24, "roles": ["current_trace", "observed_day_max"], "support": ["temperature_trace"]},
                heating_path="peak_locked",
                source_trust="late_context_only",
            )
        ],
        truth_rows=[{"icao": "EFHK", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
        heat_rows=[{"icao": "EFHK", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "surface_too_broad" in row["brain_gaps"]
    assert "runner_up_too_close" in row["brain_gaps"]


def test_gap_repair_runner_up_too_close_is_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EDDM",
                best_probability=0.35,
                runner_up_buckets=[{"bucket": 20, "probability": 0.31}],
                bucket_risk="neighbor_bucket_risk",
                confidence=45,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "runner_up_too_close" in row["brain_gaps"]


def test_gap_repair_demotes_watch_only_forward_surface_blur_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EGLC",
                brain_verdict="brain_weather_watch",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=5,
                best_probability=0.340773,
                runner_up_buckets=[
                    {"bucket": 16, "probability": 0.27552, "roles": ["next_threshold"], "support": ["heating_path_threshold"]},
                    {"bucket": 18, "probability": 0.233491, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
                ],
                heating_path="accelerating",
                source_trust="medium_weather_trust",
                temperature_core_verdict="watch",
                temperature_core_source_conflict_class="advisory_nowcast_conflict",
                temperature_core_source_response_issues="medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                timing_watch_is_signal=False,
                timing_watch_state="none",
                confidence=43,
            )
        ],
        weather_rows=[
            {
                "icao": "EGLC",
                "weather_trust_verdict": "weather_context_watch",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": 0.0,
            }
        ],
        heat_rows=[{"icao": "EGLC", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "EGLC", "detected_at_utc": "2026-06-09T09:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "source_advisory_watch" in row["brain_gaps"]
    assert "surface_too_broad" in row["brain_gaps"]
    assert "runner_up_too_close" in row["brain_gaps"]
    assert "validate_watch_only_surface_blur_against_next_truth" in row["repair_actions"]
    assert "validate_watch_only_runner_distance_against_next_truth" in row["repair_actions"]


def test_gap_repair_demotes_watchable_weather_watch_surface_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EPWA",
                brain_verdict="brain_weather_watch",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_watchable",
                surface_width=5,
                best_probability=0.428323,
                runner_up_buckets=[
                    {"bucket": 28, "probability": 0.21627, "roles": ["observed_day_max"], "support": ["temperature_trace"]},
                    {"bucket": 30, "probability": 0.21627, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
                    {"bucket": 27, "probability": 0.069569, "roles": ["current_trace"], "support": ["temperature_trace"]},
                ],
                heating_path="accelerating",
                source_trust="high_weather_trust",
                temperature_core_verdict="watch",
                temperature_core_source_conflict_class="late_context_conflict_watch",
                temperature_core_source_response_issues="late_context_conflict_advisory|preview_blocked",
                confidence=43,
            )
        ],
        weather_rows=[
            {
                "icao": "EPWA",
                "weather_trust_verdict": "supports_early_heating_path",
                "weather_impact": "weather_supports_heating",
            }
        ],
        heat_rows=[{"icao": "EPWA", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "EPWA", "detected_at_utc": "2026-06-09T08:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "surface_too_broad" in row["brain_gaps"]
    assert "validate_watchable_surface_against_next_truth" in row["repair_actions"]
    assert row["primary_repair"] == "validate_source_advisory_against_next_truth"


def test_gap_repair_uses_surface_concentration_for_neighbor_blur(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                best_probability=0.28108,
                runner_up_buckets=[{"bucket": 80, "probability": 0.267696}],
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=4,
                surface_runner_gap=0.013384,
                surface_entropy=0.97,
                confidence=35,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["surface_concentration"] == "surface_neighbor_blur"
    assert "surface_too_broad" in row["brain_gaps"]
    assert "tighten_primary_vs_runner_weather_separation" in row["repair_actions"]


def test_gap_repair_suppresses_late_context_uncertainty_noise(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KHOU",
                brain_verdict="brain_uncertain",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=4,
                surface_runner_gap=0.05273,
                best_probability=0.286,
                runner_up_buckets=[{"bucket": 93, "probability": 0.23327}],
                heating_path="stalling",
                source_trust="medium_weather_trust",
                confidence=27,
            )
        ],
        weather_rows=[
            {
                "icao": "KHOU",
                "weather_trust_verdict": "late_weather_context_only",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.12,
                "cloud_signal": "cloud_neutral",
                "wind_signal": "light_mix",
                "precip_signal": "no_precip_signal",
            }
        ],
        truth_rows=[{"icao": "KHOU", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
        heat_rows=[{"icao": "KHOU", "heating_path": "stalling"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["brain_gaps"] == ["pending_truth"]
    assert row["primary_repair"] == "wait_for_truth_before_scoring"


def test_gap_repair_separates_weather_variables_from_neighbor_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=4,
                surface_runner_gap=0.013384,
            )
        ],
        weather_rows=[
            {
                "icao": "KMIA",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "weather_impact": "weather_suppresses_heating",
                "weather_impact_score": -1.75,
                "cloud_signal": "mixed_cloud_risk",
                "moisture_signal": "humid_heating_suppression",
            }
        ],
    )

    row = payload["rows"][0]
    assert "weather_variables_disagree_with_heating" in row["brain_gaps"]
    assert "separate_weather_variables_from_neighbor_surface" in row["repair_actions"]
    assert row["weather_impact"] == "weather_suppresses_heating"
    assert row["moisture_signal"] == "humid_heating_suppression"


def test_gap_repair_demotes_explained_weather_suppression_on_observed_primary(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                brain_verdict="brain_uncertain",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_concentrated",
                surface_width=2,
                best_probability=0.644988,
                runner_up_buckets=[
                    {
                        "bucket": 83,
                        "probability": 0.324574,
                        "roles": ["next_threshold"],
                        "support": ["heating_path_threshold", "weather_suppression_caution"],
                    }
                ],
                primary_bucket=82,
                primary_bucket_role={
                    "bucket": 82,
                    "roles": ["current_trace", "observed_day_max"],
                    "support": ["temperature_trace"],
                },
                source_trust="low_or_watch_weather_trust",
            )
        ],
        weather_rows=[
            {
                "icao": "KMIA",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "weather_impact": "weather_suppresses_heating",
                "weather_impact_score": -2.25,
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
            }
        ],
        truth_rows=[{"icao": "KMIA", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "weather_variables_disagree_with_heating" not in row["brain_gaps"]
    assert row["primary_repair"] == "wait_for_truth_before_scoring"


def test_gap_repair_prioritizes_fragile_weather_weighting_over_broad_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KORD",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_watchable",
                surface_width=5,
                surface_runner_gap=0.111988,
            )
        ],
        weather_rows=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.5,
                "cloud_signal": "cloud_suppression",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
    )

    row = payload["rows"][0]
    assert "surface_too_broad" in row["brain_gaps"]
    assert "weather_variables_disagree_with_heating" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_weather_variable_weighting_or_heating_path"


def test_gap_repair_demotes_weak_neutral_weather_caution_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EGLC",
                brain_verdict="brain_blocked_source",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_watchable",
                surface_width=5,
                surface_runner_gap=0.11043,
                primary_bucket_role={"bucket": 17, "roles": ["forecast_target"], "support": ["model_tmax"]},
                runner_up_buckets=[
                    {"bucket": 16, "probability": 0.240343, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
                    {"bucket": 18, "probability": 0.240343, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
                    {"bucket": 15, "probability": 0.091228, "roles": ["next_threshold"], "support": ["heating_path_threshold"]},
                ],
                heating_path="accelerating",
                source_trust="source_clearance_synced",
            )
        ],
        weather_rows=[
            {
                "icao": "EGLC",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.25,
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "no_precip_signal",
            }
        ],
        heat_rows=[{"icao": "EGLC", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "EGLC", "detected_at_utc": "2026-06-09T08:00:00+00:00", "audit_verdict": "pending_truth"}],
        clearance_rows=[{"icao": "EGLC", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "weather_caution_watch" in row["brain_gaps"]
    assert "weather_variables_disagree_with_heating" not in row["brain_gaps"]
    assert row["primary_repair"] == "validate_weather_caution_against_next_truth"


def test_gap_repair_demotes_single_cloud_cap_when_fast_heating_profile_explains_it(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "MMMX",
                brain_verdict="brain_uncertain",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_watchable",
                surface_width=5,
                surface_runner_gap=0.11043,
                best_probability=0.351,
                confidence=0,
                primary_bucket_role={"bucket": 21, "roles": ["forecast_target"], "support": ["model_tmax"]},
                runner_up_buckets=[
                    {"bucket": 20, "probability": 0.240343, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
                    {"bucket": 22, "probability": 0.240343, "roles": ["current_trace", "observed_day_max"], "support": ["temperature_trace"]},
                    {
                        "bucket": 23,
                        "probability": 0.091228,
                        "roles": ["next_threshold"],
                        "support": ["heating_path_threshold", "weather_suppression_caution"],
                    },
                ],
                city_profile={"head_bias": "do_not_overweight_single_cloud_cap_against_fast_heating"},
            )
        ],
        weather_rows=[
            {
                "icao": "MMMX",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.5,
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "neutral_moisture",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        heat_rows=[{"icao": "MMMX", "heating_path": "accelerating"}],
        truth_rows=[{"icao": "MMMX", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "weather_variables_disagree_with_heating" not in row["brain_gaps"]
    assert row["primary_repair"] == "wait_for_truth_before_scoring"


def test_gap_repair_demotes_late_missing_weather_variables_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KSFO",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
            )
        ],
        weather_rows=[
            {
                "icao": "KSFO",
                "weather_trust_verdict": "insufficient_weather_variables",
                "weather_source": "day_state_with_archive_fallback",
            }
        ],
        heat_rows=[{"icao": "KSFO", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "weather_variables_incomplete" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


