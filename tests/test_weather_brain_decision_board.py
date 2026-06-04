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
