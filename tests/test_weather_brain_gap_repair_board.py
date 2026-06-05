import json
from pathlib import Path

from scripts import weather_brain_gap_repair_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def brain_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Shenzhen",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 34,
        "runner_up_buckets": [{"bucket": 35, "probability": 0.22}],
        "best_probability": 0.58,
        "confidence": 82,
        "heating_path": "accelerating",
        "source_trust": "high_weather_trust",
        "bucket_risk": "focused_bucket_risk",
        "why_this_bucket": "primary=34",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    brain_rows: list[dict],
    truth_rows: list[dict] | None = None,
    ladder_rows: list[dict] | None = None,
    weather_rows: list[dict] | None = None,
    heat_rows: list[dict] | None = None,
    clearance_rows: list[dict] | None = None,
) -> dict:
    brain = tmp_path / "brain.json"
    truth = tmp_path / "truth.json"
    ladder = tmp_path / "ladder.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    clearance = tmp_path / "clearance.json"
    write_json(brain, {"rows": brain_rows})
    write_json(truth, {"rows": truth_rows or []})
    write_json(ladder, {"rows": ladder_rows or []})
    write_json(weather, {"rows": weather_rows or []})
    write_json(heat, {"rows": heat_rows or []})
    write_json(clearance, {"rows": clearance_rows or []})
    return board.build_payload(
        brain_json=brain,
        truth_audit_json=truth,
        bucket_ladder_health_json=ladder,
        weather_impact_json=weather,
        heating_path_json=heat,
        source_clearance_json=clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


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


def test_gap_repair_truth_wrong_bucket_is_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("ZGSZ")],
        truth_rows=[
            {
                "icao": "ZGSZ",
                "detected_at_utc": "2026-06-04T01:00:00+00:00",
                "audit_verdict": "wrong_bucket",
                "truth_bucket": 31,
                "bucket_error": 3,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert "truth_miss:wrong_bucket" in row["brain_gaps"]
    assert row["primary_repair"] == "open_brain_lesson_and_repair_surface_heating_reason"


def test_gap_repair_pending_truth_is_only_p2_when_no_other_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("LTAC", confidence=82)],
        truth_rows=[{"icao": "LTAC", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "pending_truth" in row["brain_gaps"]
    assert row["primary_repair"] == "wait_for_truth_before_scoring"


def test_gap_repair_late_context_surface_missing_is_not_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "UUEE",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "UUEE",
                "surface_status": "surface_missing",
            }
        ],
        truth_rows=[{"icao": "UUEE", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
        heat_rows=[{"icao": "UUEE", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "late_context_only" in row["brain_gaps"]
    assert "probability_surface_weak" in row["brain_gaps"]


def test_gap_repair_missing_bucket_surface_is_p1_without_active_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KORD",
                brain_verdict="brain_missing_bucket",
                primary_bucket=None,
                runner_up_buckets=[],
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "KORD",
                "surface_status": "surface_missing",
                "action": "repair_probability_surface",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["primary_repair"] == "repair_probability_surface"


def test_gap_repair_late_verify_quote_coverage_is_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RJTT",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "RJTT",
                "surface_status": "surface_ok",
                "action": "verify_quote_coverage",
            }
        ],
        heat_rows=[{"icao": "RJTT", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_current_market_gap_stays_p0_even_when_late(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=18,
            )
        ],
        ladder_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "quote_status": "quote_ok",
                "action": "repair_market_bucket_coverage",
                "market_gap_buckets": [25],
            }
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_bucket_surface_or_ladder_coverage"


def test_gap_repair_demotes_current_market_gap_when_bucket_is_visible_in_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_late_context",
                primary_bucket=26,
                runner_up_buckets=[{"bucket": 25, "probability": 0.23}, {"bucket": 27, "probability": 0.23}],
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=18,
            )
        ],
        ladder_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "quote_status": "quote_ok",
                "action": "repair_market_bucket_coverage",
                "market_gap_buckets": [25],
            }
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_spent_source_block_is_p1_not_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                brain_verdict="brain_blocked_source",
                heating_path="peak_locked",
                source_trust="source_repair_required",
                confidence=0,
            )
        ],
        heat_rows=[{"icao": "KMIA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "source_blocks_brain" in row["brain_gaps"]


def test_gap_repair_demotes_core_only_source_block_outside_active_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RCSS",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=1,
                heating_path="preheat",
            )
        ],
        heat_rows=[{"icao": "RCSS", "heating_path": "preheat"}],
        truth_rows=[{"icao": "RCSS", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "source_blocks_brain" in row["brain_gaps"]


def test_gap_repair_does_not_use_stale_ladder_row_for_current_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EGLC",
                local_date="2026-06-04",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        ladder_rows=[
            {
                "icao": "EGLC",
                "local_date": "2026-06-03",
                "surface_status": "surface_ok",
                "action": "repair_market_bucket_coverage",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" not in row["brain_gaps"]


def test_gap_repair_separates_weather_archive_date_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("KLAX", brain_verdict="brain_uncertain", source_trust="low_or_watch_weather_trust")],
        weather_rows=[
            {
                "icao": "KLAX",
                "weather_trust_verdict": "insufficient_weather_variables",
                "weather_source": "hourly_archive_date_gap",
            }
        ],
    )

    row = payload["rows"][0]
    assert "weather_archive_date_gap" in row["brain_gaps"]
    assert "weather_variables_incomplete" not in row["brain_gaps"]
    assert "backfill_or_refresh_hourly_weather_archive_for_brain_date" in row["repair_actions"]


def test_gap_repair_marks_missing_temperature_trace_before_bucket_judgment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "HKO",
                brain_verdict="brain_uncertain",
                core_confidence="core_confidence_low",
                temperature_core_verdict="blocked_missing_trace",
                heating_path="preheat",
                source_trust="low_or_watch_weather_trust",
                confidence=7,
            )
        ],
        heat_rows=[{"icao": "HKO", "heating_path": "preheat"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "temperature_trace_missing" in row["brain_gaps"]
    assert "restore_temperature_trace_before_bucket_judgment" in row["repair_actions"]
    assert row["primary_repair"] == "restore_temperature_trace_before_bucket_judgment"


def test_gap_repair_drops_source_block_after_clearance(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "FACT",
                brain_verdict="brain_blocked_source",
                heating_path="peak_locked",
                source_trust="source_repair_required",
                confidence=0,
            )
        ],
        heat_rows=[{"icao": "FACT", "heating_path": "peak_locked"}],
        clearance_rows=[{"icao": "FACT", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "source_clearance_synced"
    assert "source_blocks_brain" not in row["brain_gaps"]
    assert row["source_clearance_verdict"] == "clear_to_watch"


def test_gap_repair_does_not_drop_source_block_when_current_ladder_requires_evidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RPLL",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "RPLL",
                "action": "collect_source_evidence",
                "source_status": "source_evidence_watch",
            }
        ],
        clearance_rows=[{"icao": "RPLL", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert "source_blocks_brain" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_or_clear_source_before_model_judgment"


def test_gap_repair_keeps_core_blocked_source_ahead_of_weather_weighting(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "MMMX",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=0,
            )
        ],
        weather_rows=[
            {
                "icao": "MMMX",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.5,
                "cloud_signal": "cloud_suppression",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["core_confidence"] == "core_blocked_source"
    assert "source_blocks_brain" in row["brain_gaps"]
    assert "weather_variables_disagree_with_heating" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_or_clear_source_before_model_judgment"
