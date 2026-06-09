import json
from pathlib import Path

from scripts import weather_brain_decision_board as brain


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def temp_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Shenzhen",
        "local_date": "2026-06-04",
        "market_unit": "C",
        "core_verdict": "watch",
    }
    row.update(overrides)
    return row


def heat_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {"icao": icao, "heating_path": "accelerating"}
    row.update(overrides)
    return row


def weather_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {"icao": icao, "weather_trust_verdict": "supports_early_heating_path"}
    row.update(overrides)
    return row


def confidence_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {"icao": icao, "core_confidence": "core_confidence_high", "core_confidence_score": 85}
    row.update(overrides)
    return row


def probability_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "market_unit": "C",
        "best_bucket": 34,
        "best_probability": 0.58,
        "probability_method": "herbie_probability_surface",
        "probabilities": {"33": 0.16, "34": 0.58, "35": 0.26},
        "probability_summary": "33:16.0% / 34:58.0% / 35:26.0%",
    }
    row.update(overrides)
    return row


def profile_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "moisture_profile": "humid",
        "water_proximity": "coastal_or_marine",
        "thermal_style": "slow_heating_or_capped",
        "cloud_behavior": "current_cloud_cap",
        "wind_behavior": "sea_breeze_or_marine_wind_risk",
        "bucket_behavior": "upper_bucket_requires_clear_dry_breakout",
        "head_bias": "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout",
        "profile_confidence": 70,
        "profile_reasons": ["base_moisture=humid", "water=coastal_or_marine"],
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, temp=None, heat=None, weather=None, conf=None, prob=None, ladder=None, clearance=None, rulebook=None, profile=None) -> dict:
    temp_p = tmp_path / "temp.json"
    heat_p = tmp_path / "heat.json"
    weather_p = tmp_path / "weather.json"
    conf_p = tmp_path / "conf.json"
    prob_p = tmp_path / "prob.json"
    ladder_p = tmp_path / "ladder.json"
    clearance_p = tmp_path / "clearance.json"
    rulebook_p = tmp_path / "rulebook.json"
    profile_p = tmp_path / "profile.json"
    write_json(temp_p, {"rows": temp or [temp_row()]})
    write_json(heat_p, {"rows": heat or [heat_row()]})
    write_json(weather_p, {"rows": weather or [weather_row()]})
    write_json(conf_p, {"rows": conf or [confidence_row()]})
    write_json(prob_p, {"rows": prob or [probability_row()]})
    write_json(ladder_p, {"rows": ladder or []})
    write_json(clearance_p, {"rows": clearance or []})
    write_json(rulebook_p, {"rows": rulebook or []})
    write_json(profile_p, {"rows": profile or []})
    return brain.build_payload(
        temperature_core_json=temp_p,
        heating_path_json=heat_p,
        weather_impact_json=weather_p,
        core_confidence_json=conf_p,
        bucket_probability_json=prob_p,
        bucket_ladder_health_json=ladder_p,
        source_clearance_json=clearance_p,
        rulebook_json=rulebook_p,
        city_profile_json=profile_p,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_weather_brain_focuses_primary_bucket_without_market_inputs(tmp_path: Path) -> None:
    payload = build(tmp_path)

    row = payload["rows"][0]
    assert row["brain_verdict"] == "brain_primary_bucket_focus"
    assert row["primary_bucket"] == 34
    assert row["runner_up_buckets"][0]["bucket"] == 35
    assert row["market_inputs_used"] is False
    assert row["strategy_inputs_used"] is False
    assert "primary=34" in row["why_this_bucket"]


def test_weather_brain_carries_city_profile_inside_view_without_changing_focus(tmp_path: Path) -> None:
    payload = build(tmp_path, profile=[profile_row()])

    row = payload["rows"][0]
    assert row["brain_verdict"] == "brain_primary_bucket_focus"
    assert row["city_profile"]["moisture_profile"] == "humid"
    assert row["city_profile"]["bucket_behavior"] == "upper_bucket_requires_clear_dry_breakout"
    assert row["city_profile_confidence"] == 70
    assert "city_bias=be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout" in row["why_this_bucket"]
    assert "city profile needs clear/dry breakout before upper bucket chase" in row["what_would_change_my_mind"]


def test_weather_brain_keeps_neighbor_watch_when_surface_is_close(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        prob=[
            probability_row(
                best_bucket=34,
                best_probability=0.38,
                probabilities={"33": 0.29, "34": 0.38, "35": 0.33},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["brain_verdict"] == "brain_primary_with_neighbor_watch"
    assert row["bucket_risk"] == "neighbor_bucket_risk"
    assert "neighbor_bucket_close" in row["bucket_risk_notes"]


def test_weather_brain_names_bucket_hold_market_catchup(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row("RJTT", city="Tokyo", core_verdict="blocked_late")],
        heat=[heat_row("RJTT", heating_path="peak_locked")],
        weather=[weather_row("RJTT", weather_trust_verdict="late_weather_context_only")],
        conf=[confidence_row("RJTT", core_confidence="core_bucket_hold_watch", core_confidence_score=48)],
        prob=[
            probability_row(
                "RJTT",
                city="Tokyo",
                best_bucket=20,
                best_probability=0.58,
                probabilities={"19": 0.20, "20": 0.58, "21": 0.22},
                bucket_posture="bucket_hold_watch",
                bucket_roles={
                    "20": {
                        "bucket": 20,
                        "probability": 0.58,
                        "roles": ["current_trace", "observed_day_max", "forecast_target"],
                        "support": ["temperature_trace", "model_tmax"],
                    }
                },
                surface_concentration="surface_concentrated",
                runner_gap=0.36,
            )
        ],
        ladder=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-04",
                "action": "watch_ok",
                "source_status": "source_ok",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "bucket_hold_watch"
    assert row["brain_verdict"] == "brain_bucket_hold_market_catchup"
    assert "current bucket loses observed day-max support" in row["what_would_change_my_mind"]


def test_weather_brain_explains_surface_concentration(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        prob=[
            probability_row(
                best_bucket=81,
                best_probability=0.28108,
                probabilities={"79": 0.18342, "80": 0.267696, "81": 0.28108, "82": 0.208803},
                surface_concentration="surface_neighbor_blur",
                surface_width=4,
                runner_gap=0.013384,
                surface_entropy=0.97,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["surface_concentration"] == "surface_neighbor_blur"
    assert row["surface_width"] == 4
    assert row["surface_runner_gap"] == 0.013384
    assert "surface=surface_neighbor_blur" in row["why_this_bucket"]
    assert "runner_gap:0.013" in row["bucket_risk_notes"]


def test_weather_brain_carries_bucket_roles_into_primary_and_runners(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        prob=[
            probability_row(
                best_bucket=82,
                best_probability=0.365947,
                probabilities={"81": 0.236095, "82": 0.365947, "83": 0.184},
                bucket_roles={
                    "81": {"bucket": 81, "roles": ["forecast_target"], "support": ["model_tmax"]},
                    "82": {
                        "bucket": 82,
                        "roles": ["current_trace", "observed_day_max"],
                        "support": ["temperature_trace"],
                    },
                    "83": {
                        "bucket": 83,
                        "roles": ["next_threshold"],
                        "support": ["heating_path_threshold", "weather_suppression_caution"],
                    },
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["primary_bucket"] == 82
    assert row["primary_bucket_role"]["roles"] == ["current_trace", "observed_day_max"]
    assert "role=current_trace,observed_day_max" in row["why_this_bucket"]
    assert "support=temperature_trace" in row["why_this_bucket"]
    by_bucket = {item["bucket"]: item for item in row["runner_up_buckets"]}
    assert by_bucket[81]["roles"] == ["forecast_target"]
    assert by_bucket[81]["support"] == ["model_tmax"]
    assert by_bucket[83]["roles"] == ["next_threshold"]


def test_weather_brain_marks_vision_repair_before_bucket_confidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        ladder=[{"icao": "ZGSZ", "health_status": "market_gap", "blockers": ["repair_partial_quote_coverage"]}],
    )

    row = payload["rows"][0]
    assert row["brain_verdict"] == "brain_bucket_vision_repair"
    assert row["source_trust"] == "bucket_vision_incomplete"
    assert "full bucket ladder/probability surface becomes complete" in row["what_would_change_my_mind"]


def test_weather_brain_does_not_mix_missing_weather_variables_with_source_trust(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        weather=[weather_row(weather_trust_verdict="insufficient_weather_variables")],
    )

    row = payload["rows"][0]
    assert row["weather_trust_verdict"] == "insufficient_weather_variables"
    assert row["source_trust"] == "low_or_watch_weather_trust"
    assert row["brain_verdict"] == "brain_primary_bucket_focus"


def test_weather_brain_prefers_current_ladder_row_over_historical_backfill(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        ladder=[
            {
                "icao": "ZGSZ",
                "action": "backfill_market_bucket_coverage_lesson",
                "local_date": "2026-06-03",
                "surface_status": "surface_missing",
            },
            {
                "icao": "ZGSZ",
                "action": "watch_ok",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "source_status": "source_ok",
            },
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "low_or_watch_weather_trust"
    assert row["brain_verdict"] != "brain_blocked_source"


def test_weather_brain_treats_bucket_coverage_as_vision_not_source_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        ladder=[
            {
                "icao": "ZGSZ",
                "action": "repair_market_bucket_coverage",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "source_status": "source_evidence_watch",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "bucket_vision_incomplete"
    assert row["brain_verdict"] == "brain_bucket_vision_repair"


def test_weather_brain_keeps_source_repair_gate_advisory_when_temperature_core_is_watch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[
            temp_row(
                icao="LLBG",
                city="Tel Aviv",
                core_verdict="watch",
                brain_gate_recommendation="source_repair_required",
                source_conflict_class="hard_source_conflict",
            )
        ],
        heat=[heat_row(icao="LLBG", heating_path="accelerating")],
        weather=[weather_row(icao="LLBG", weather_trust_verdict="supports_early_heating_path")],
        conf=[confidence_row(icao="LLBG", core_confidence="core_confidence_medium", core_confidence_score=50)],
        prob=[
            probability_row(
                icao="LLBG",
                best_bucket=30,
                best_probability=0.34,
                probabilities={"29": 0.28, "30": 0.34, "31": 0.32},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "low_or_watch_weather_trust"
    assert row["brain_verdict"] != "brain_blocked_source"


def test_weather_brain_does_not_renormalize_window_probabilities(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        prob=[
            probability_row(
                best_bucket=25,
                best_probability=0.216955,
                probabilities={
                    "21": 0.007935,
                    "22": 0.029857,
                    "23": 0.080589,
                    "24": 0.184178,
                    "25": 0.216955,
                    "26": 0.216451,
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["primary_bucket"] == 25
    assert row["runner_up_buckets"][0]["bucket"] == 26
    assert row["runner_up_buckets"][0]["probability"] == 0.216451


def test_weather_brain_uses_ladder_row_matching_local_date(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        prob=[probability_row(local_date="2026-06-04")],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "action": "repair_market_bucket_coverage",
                "surface_status": "surface_ok",
            },
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "watch_ok",
                "surface_status": "surface_ok",
                "source_status": "source_ok",
            },
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "high_weather_trust"
    assert row["brain_verdict"] == "brain_primary_bucket_focus"


def test_weather_brain_syncs_cleared_source_with_decision_trust(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        conf=[confidence_row(core_confidence="core_blocked_late", core_confidence_score=5)],
        heat=[heat_row(heating_path="peak_locked")],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "collect_clean_samples",
                "source_status": "source_clean_sample_collection",
                "surface_status": "surface_ok",
            }
        ],
        clearance=[{"icao": "ZGSZ", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert row["source_trust"] == "late_context_only"
    assert row["brain_verdict"] == "brain_late_context"


def test_weather_brain_keeps_late_context_ahead_of_sampling_repair_status(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row(core_verdict="blocked_late", brain_gate_recommendation="advisory_watch")],
        conf=[confidence_row(core_confidence="core_blocked_late", core_confidence_score=5)],
        heat=[heat_row(heating_path="peak_locked")],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "backfill_market_bucket_coverage_lesson",
                "source_status": "source_clean_sample_collection",
                "surface_status": "surface_ok",
            }
        ],
        clearance=[{"icao": "ZGSZ", "clearance_verdict": "continue_sampling"}],
    )

    row = payload["rows"][0]
    assert row["source_clearance_verdict"] == "continue_sampling"
    assert row["temperature_core_verdict"] == "blocked_late"
    assert row["source_trust"] == "late_context_only"
    assert row["brain_verdict"] == "brain_late_context"


def test_weather_brain_promotes_pre_peak_late_context_to_runner_watch_not_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row(core_verdict="blocked_late", brain_gate_recommendation="advisory_watch")],
        conf=[confidence_row(core_confidence="core_blocked_late", core_confidence_score=5)],
        heat=[heat_row(heating_path="accelerating")],
        weather=[weather_row(weather_trust_verdict="supports_early_heating_path")],
        prob=[
            probability_row(
                best_bucket=25,
                best_probability=0.34,
                probabilities={"24": 0.28, "25": 0.34, "26": 0.30},
            )
        ],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "watch_ok",
                "source_status": "source_late_context",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "late_context_only"
    assert row["brain_verdict"] == "brain_pre_peak_runner_watch"
    assert row["timing_watch_state"] == "pre_peak_runner_watch"
    assert row["timing_watch_is_signal"] is False
    assert row["timing_watch_paper_lane"] == "watch_only_not_signal"
    assert "runner_or_neighbor_bucket_visible" in row["timing_watch_reasons"]


def test_weather_brain_keeps_soft_source_warning_out_of_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "normal_watch_or_lesson",
                "source_status": "source_warning",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "low_or_watch_weather_trust"
    assert row["brain_verdict"] != "brain_blocked_source"


def test_weather_brain_lets_fresh_temperature_core_late_clear_stale_source_confidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row(core_verdict="blocked_late")],
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        heat=[heat_row(heating_path="peak_locked")],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "watch_ok",
                "source_status": "source_late_context",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["temperature_core_verdict"] == "blocked_late"
    assert row["core_confidence"] == "core_blocked_late"
    assert row["source_trust"] == "late_context_only"
    assert row["brain_verdict"] == "brain_late_context"


def test_weather_brain_lets_fresh_temperature_core_watch_clear_stale_source_confidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[
            temp_row(
                core_verdict="watch",
                source_grade="B",
                core_blockers=["note:source_status:warning", "note:source_issue:preview_blocked"],
            )
        ],
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "watch_ok",
                "source_status": "source_ok",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["temperature_core_verdict"] == "watch"
    assert row["core_confidence"] == "core_confidence_medium"
    assert row["source_trust"] == "medium_weather_trust"
    assert row["brain_verdict"] != "brain_blocked_source"


def test_weather_brain_does_not_clear_stale_source_confidence_when_fresh_core_still_has_hard_source_grade(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row(core_verdict="watch", source_grade="D", core_blockers=["source_grade:D"])],
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
    )

    row = payload["rows"][0]
    assert row["temperature_core_verdict"] == "watch"
    assert row["core_confidence"] == "core_blocked_source"
    assert row["source_trust"] == "low_or_watch_weather_trust"


def test_weather_brain_ignores_stale_ladder_source_repair_when_normalized_gate_is_advisory(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[
            temp_row(
                core_verdict="watch",
                source_grade="C",
                source_conflict_class="candidate_for_advisory_downgrade",
                brain_gate_recommendation="advisory_watch",
                brain_gate_confidence_cap=58,
                core_blockers=[
                    "note:source_status:warning",
                    "note:source_issue:weak_source_grade_D_obs_support_advisory",
                ],
            )
        ],
        conf=[confidence_row(core_confidence="core_blocked_source", core_confidence_score=0)],
        ladder=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-04",
                "action": "collect_clean_samples",
                "source_status": "source_runtime_repair",
                "surface_status": "surface_ok",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["temperature_core_verdict"] == "watch"
    assert row["core_confidence"] == "core_confidence_medium"
    assert row["source_trust"] == "medium_weather_trust"
    assert row["brain_verdict"] != "brain_blocked_source"


def test_weather_brain_applies_brain_gate_confidence_cap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[
            temp_row(
                core_verdict="watch",
                source_grade="C",
                brain_gate_recommendation="advisory_watch",
                brain_gate_confidence_cap=40,
                brain_gate_reason="advisory_nowcast_conflict",
                source_role="weather_fact_primary",
                primary_observed_source="metar",
                settlement_reference_source="market_station",
                settlement_detached=True,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["confidence"] == 40
    assert row["brain_verdict"] == "brain_weather_watch"
    assert row["temperature_core_brain_gate_recommendation"] == "advisory_watch"
    assert row["temperature_core_source_role"] == "weather_fact_primary"


def test_weather_brain_applies_city_rulebook_memory_to_runner_hypothesis(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[temp_row("ZUUU", city="Chengdu")],
        heat=[heat_row("ZUUU", heating_path="accelerating")],
        weather=[weather_row("ZUUU")],
        conf=[confidence_row("ZUUU")],
        prob=[
            probability_row(
                "ZUUU",
                best_bucket=31,
                best_probability=0.41,
                probabilities={"30": 0.25, "31": 0.41, "33": 0.20},
            )
        ],
        rulebook=[
            {
                "rule_id": "city_zuuu_time_heating_early_detection",
                "rule_type": "city_weather_brain_rule",
                "affected_icaos": ["ZUUU"],
                "source_lesson_lane": "time_heating_early_detection",
                "focus_bucket": 32,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["rulebook_applied"] is True
    assert row["applicable_rule_ids"] == ["city_zuuu_time_heating_early_detection"]
    assert row["rulebook_focus_buckets"] == [32]
    assert any(item["bucket"] == 32 and item["source"] == "weather_brain_rulebook" for item in row["runner_up_buckets"])
    assert "city rulebook memory no longer matches live heating path" in row["what_would_change_my_mind"]
    assert row["market_inputs_used"] is False
    assert row["orders_sent"] == 0


def test_weather_brain_applies_taf_vs_observed_heating_reasoning_rule(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp=[
            temp_row(
                "KBKF",
                city="Denver Buckley",
                market_unit="F",
                current_bucket=88,
                day_max_bucket=88,
                source_response_flags=["taf_conflict", "stale_metar"],
                source_response_issues=["source_conflict"],
            )
        ],
        heat=[heat_row("KBKF", heating_path="accelerating")],
        weather=[weather_row("KBKF", weather_trust_verdict="dry_air_heating_support")],
        conf=[confidence_row("KBKF")],
        prob=[
            probability_row(
                "KBKF",
                market_unit="F",
                best_bucket=86,
                best_probability=0.44,
                probabilities={"84": 0.08, "85": 0.24, "86": 0.44, "87": 0.24},
            )
        ],
        rulebook=[
            {
                "rule_id": "taf_vs_observed_heating_path",
                "rule_type": "source_weather_reasoning",
                "affected_icaos": ["KBKF"],
                "priority": "P1",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["rulebook_applied"] is True
    assert row["applicable_rule_ids"] == ["taf_vs_observed_heating_path"]
    assert row["rulebook_reasoning_rules"] == ["taf_vs_observed_heating_path"]
    assert "rulebook_taf_conflict_treated_as_caution_when_observed_heating_is_fast" in row["rulebook_adjustment_notes"]
    assert "rulebook_kept_observed_88_visible" in row["rulebook_adjustment_notes"]
    assert any(item["bucket"] == 88 and item["source"] == "observed_heating_path" for item in row["runner_up_buckets"])
    assert "observed heating path slows or fresh observations stop corroborating the bucket" in row["what_would_change_my_mind"]
    assert row["rulebook_focus_buckets"] == []
    assert row["market_inputs_used"] is False
    assert row["orders_sent"] == 0
