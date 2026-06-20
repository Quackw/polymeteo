from __future__ import annotations

import json
from pathlib import Path

from scripts import bucket_probability_core_board as bpcb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def temp_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Toronto",
        "local_date": "2026-06-02",
        "market_unit": "C",
        "current_bucket": 19,
        "day_max_bucket": 19,
        "forecast_bucket": 20,
        "next_bucket": 20,
        "distance_to_next_bucket": 0.8,
        "core_verdict": "watch",
    }
    row.update(overrides)
    return row


def heat_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {"icao": icao, "heating_path": "accelerating"}
    row.update(overrides)
    return row


def weather_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "weather_trust_verdict": "supports_early_heating_path",
        "weather_impact_score": 2.0,
    }
    row.update(overrides)
    return row


def confidence_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {"icao": icao, "core_confidence": "core_confidence_medium", "core_confidence_score": 55}
    row.update(overrides)
    return row


def test_bucket_probability_core_uses_herbie_and_boosts_next_bucket(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(temp, {"rows": [temp_row()]})
    write_json(heat, {"rows": [heat_row()]})
    write_json(weather, {"rows": [weather_row()]})
    write_json(confidence, {"rows": [confidence_row()]})
    write_json(
        herbie,
        {
            "surfaces": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-02",
                    "generated_at_utc": "2026-06-02T12:00:00+00:00",
                    "probabilities": {"19": 0.45, "20": 0.35, "21": 0.20},
                    "best_bucket_c": 19,
                    "best_probability": 0.45,
                }
            ]
        },
    )

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["probability_method"] == "herbie_probability_surface"
    assert row["herbie_surface_status"] == "matched_current_local_date"
    assert row["bucket_posture"] == "next_bucket_watch"
    assert row["next_bucket_probability"] > 0.35
    assert row["surface_concentration"] in {"surface_watchable", "surface_neighbor_blur"}
    assert row["surface_width"] == 3
    assert row["runner_gap"] is not None
    assert row["money_allowed_by_this_report"] is False


def test_bucket_probability_core_converts_c_surface_to_f_market(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(temp, {"rows": [temp_row("KDAL", city="Dallas", market_unit="F", current_bucket=69, day_max_bucket=69, forecast_bucket=70, next_bucket=70)]})
    write_json(heat, {"rows": [heat_row("KDAL")]})
    write_json(weather, {"rows": [weather_row("KDAL")]})
    write_json(confidence, {"rows": [confidence_row("KDAL")]})
    write_json(herbie, {"surfaces": [{"icao": "KDAL", "probabilities": {"20": 0.7, "21": 0.3}}]})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    probs = payload["rows"][0]["probabilities"]
    assert "68" in probs
    assert "70" in probs


def test_bucket_probability_core_ignores_stale_dated_herbie_surface(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(temp, {"rows": [temp_row("LTFM", city="Istanbul", local_date="2026-06-13", current_bucket=24, day_max_bucket=24, forecast_bucket=24, next_bucket=25)]})
    write_json(heat, {"rows": [heat_row("LTFM", heating_path="building")]})
    write_json(weather, {"rows": [weather_row("LTFM", weather_trust_verdict="supports_early_heating_path", weather_impact_score=1.0)]})
    write_json(confidence, {"rows": [confidence_row("LTFM", core_confidence="core_confidence_medium", core_confidence_score=55)]})
    write_json(
        herbie,
        {
            "surfaces": [
                {
                    "icao": "LTFM",
                    "local_date": "2026-05-07",
                    "generated_at_utc": "2026-05-11T00:34:39+00:00",
                    "probabilities": {"22": 0.33, "23": 0.25, "24": 0.09, "25": 0.02},
                }
            ]
        },
    )

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["probability_method"] == "fallback_forecast_bucket_normal"
    assert row["herbie_surface_status"] == "stale_local_date_available"
    assert row["herbie_surface_issue"] == "current_local_date_surface_missing_stale_available"
    assert row["herbie_surface_repair_lane"] == "refresh_current_local_date_herbie_surface"
    assert row["herbie_target_local_date"] == "2026-06-13"
    assert row["herbie_latest_available_local_date"] == "2026-05-07"
    assert row["herbie_local_date_gap_days"] == 37
    assert payload["summary"]["by_herbie_surface_status"]["stale_local_date_available"] == 1
    assert payload["summary"]["by_herbie_surface_issue"] == {
        "current_local_date_surface_missing_stale_available": 1
    }
    assert payload["summary"]["by_herbie_local_date_gap_days"] == {"37": 1}


def test_bucket_probability_core_labels_active_subset_missing_as_non_repair(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row("CYYZ", local_date="2026-06-20"),
                temp_row("KLGA", city="New York", local_date="2026-06-20"),
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("CYYZ"), heat_row("KLGA")]})
    write_json(weather, {"rows": [weather_row("CYYZ"), weather_row("KLGA")]})
    write_json(confidence, {"rows": [confidence_row("CYYZ"), confidence_row("KLGA")]})
    write_json(
        herbie,
        {
            "generated_at_utc": "2026-06-20T14:18:16+00:00",
            "source_path": "reports/analysis/polymeteo_2_0_herbie_tmax_shadow_latest.json",
            "surfaces": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-20",
                    "probabilities": {"20": 0.6, "21": 0.4},
                    "best_bucket_c": 20,
                    "best_probability": 0.6,
                }
            ],
        },
    )

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["CYYZ"]["herbie_surface_status"] == "matched_current_local_date"
    assert by_icao["KLGA"]["herbie_surface_status"] == "not_requested_in_active_subset"
    assert by_icao["KLGA"]["herbie_surface_issue"] == "surface_not_requested_in_active_subset"
    assert by_icao["KLGA"]["herbie_surface_repair_lane"] == "active_subset_not_a_repair"
    assert payload["summary"]["herbie_payload_coverage_mode"] == "active_subset"
    assert payload["summary"]["herbie_available_icaos"] == ["CYYZ"]
    assert payload["summary"]["by_herbie_surface_issue"] == {
        "current_surface_ready": 1,
        "surface_not_requested_in_active_subset": 1,
    }


def test_bucket_probability_core_marks_blocked_as_context_only(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(temp, {"rows": [temp_row("EPWA", core_verdict="blocked_late")]})
    write_json(heat, {"rows": [heat_row("EPWA", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("EPWA", weather_trust_verdict="late_weather_context_only")]})
    write_json(confidence, {"rows": [confidence_row("EPWA", core_confidence="core_blocked_late")]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["bucket_posture"] == "weather_context_only"
    assert "blocked:core_blocked_late" in row["adjustment_notes"]


def test_bucket_probability_core_marks_peak_locked_primary_hold_watch(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "ZSPD",
                    city="Shanghai",
                    current_bucket=25,
                    day_max_bucket=26,
                    forecast_bucket=26,
                    next_bucket=27,
                    distance_to_next_bucket=1.0,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("ZSPD", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("ZSPD", weather_trust_verdict="late_weather_context_only", weather_impact_score=-0.5)]})
    write_json(confidence, {"rows": [confidence_row("ZSPD", core_confidence="core_bucket_hold_watch", core_confidence_score=48)]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["bucket_posture"] == "bucket_hold_watch"
    assert row["best_bucket"] == 26
    assert "bucket_hold_primary:26" in row["adjustment_notes"]
    assert payload["summary"]["bucket_hold_watch_icaos"] == ["ZSPD"]


def test_bucket_probability_core_suppresses_far_forecast_when_weather_warns_against_chase(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KLAX",
                    city="Los Angeles",
                    market_unit="F",
                    current_bucket=63,
                    day_max_bucket=63,
                    forecast_bucket=73,
                    next_bucket=64,
                    distance_to_next_bucket=0.7,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KLAX", heating_path="building")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KLAX",
                    weather_trust_verdict="weather_warns_against_bucket_chase",
                    weather_impact_score=-2.25,
                )
            ]
        },
    )
    write_json(confidence, {"rows": [confidence_row("KLAX", core_confidence="core_confidence_low")]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["probability_method"] == "fallback_forecast_bucket_normal"
    assert row["best_bucket"] <= 64
    assert "weather_suppresses_upper_buckets_above:64" in row["adjustment_notes"]
    assert "weather_pull_to_current_bucket:63" in row["adjustment_notes"]


def test_bucket_probability_core_reports_neighbor_blur_surface(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(temp, {"rows": [temp_row("KMIA", city="Miami", market_unit="F", current_bucket=80, day_max_bucket=81, forecast_bucket=81, next_bucket=82)]})
    write_json(heat, {"rows": [heat_row("KMIA", heating_path="accelerating")]})
    write_json(weather, {"rows": [weather_row("KMIA", weather_trust_verdict="weather_warns_against_bucket_chase", weather_impact_score=-1.75)]})
    write_json(confidence, {"rows": [confidence_row("KMIA", core_confidence="core_confidence_medium")]})
    write_json(herbie, {"surfaces": [{"icao": "KMIA", "probabilities": {"26": 0.20, "27": 0.25, "28": 0.25, "29": 0.20, "30": 0.10}}]})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["surface_concentration"] == "surface_neighbor_blur"
    assert row["surface_width"] >= 4
    assert row["runner_gap"] <= 0.08


def test_bucket_probability_core_separates_humid_cloud_primary_from_upper_runner(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KMIA",
                    city="Miami",
                    market_unit="F",
                    current_bucket=79,
                    day_max_bucket=81,
                    forecast_bucket=81,
                    next_bucket=82,
                    distance_to_next_bucket=1.4,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KMIA", heating_path="accelerating")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KMIA",
                    weather_trust_verdict="weather_warns_against_bucket_chase",
                    weather_impact_score=-2.25,
                    cloud_signal="cloud_suppression",
                    moisture_signal="humid_heating_suppression",
                )
            ]
        },
    )
    write_json(confidence, {"rows": [confidence_row("KMIA", core_confidence="core_blocked_source", core_confidence_score=0)]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["best_bucket"] == 81
    assert row["best_probability"] < 0.5
    assert row["runner_gap"] >= 0.12
    assert row["probabilities"]["81"] > row["probabilities"]["82"]
    assert row["probabilities"]["81"] > row["probabilities"]["80"]
    assert "humid_cloud_cap_separates_primary:81" in row["adjustment_notes"]


def test_bucket_probability_core_anchors_observed_primary_when_humid_cloud_cap_is_near_next(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KMIA",
                    city="Miami",
                    market_unit="F",
                    current_bucket=82,
                    day_max_bucket=82,
                    forecast_bucket=81,
                    next_bucket=83,
                    distance_to_next_bucket=0.6,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KMIA", heating_path="accelerating")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KMIA",
                    weather_trust_verdict="weather_warns_against_bucket_chase",
                    weather_impact_score=-2.25,
                    cloud_signal="cloud_suppression",
                    moisture_signal="humid_heating_suppression",
                )
            ]
        },
    )
    write_json(confidence, {"rows": [confidence_row("KMIA", core_confidence="core_blocked_source", core_confidence_score=0)]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["best_bucket"] == 82
    assert row["best_probability"] < 0.5
    assert row["runner_gap"] >= 0.08
    assert row["probabilities"]["82"] > row["probabilities"]["81"]
    assert row["probabilities"]["82"] > row["probabilities"]["83"]
    assert "humid_cloud_cap_anchors_primary:82" in row["adjustment_notes"]


def test_bucket_probability_core_labels_weather_bucket_roles(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KMIA",
                    city="Miami",
                    market_unit="F",
                    current_bucket=82,
                    day_max_bucket=82,
                    forecast_bucket=81,
                    next_bucket=83,
                    distance_to_next_bucket=0.6,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KMIA", heating_path="accelerating")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KMIA",
                    weather_trust_verdict="weather_warns_against_bucket_chase",
                    weather_impact_score=-2.25,
                    cloud_signal="cloud_suppression",
                    moisture_signal="humid_heating_suppression",
                )
            ]
        },
    )
    write_json(confidence, {"rows": [confidence_row("KMIA", core_confidence="core_blocked_source", core_confidence_score=0)]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    roles = payload["rows"][0]["bucket_roles"]
    assert set(roles["82"]["roles"]) == {"current_trace", "observed_day_max"}
    assert "temperature_trace" in roles["82"]["support"]
    assert roles["81"]["roles"] == ["forecast_target"]
    assert "model_tmax" in roles["81"]["support"]
    assert roles["83"]["roles"] == ["next_threshold"]
    assert "weather_suppression_caution" in roles["83"]["support"]


def test_bucket_probability_core_peak_locked_anchors_to_current_bucket_even_with_far_forecast(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KLAX",
                    city="Los Angeles",
                    market_unit="F",
                    current_bucket=63,
                    day_max_bucket=63,
                    forecast_bucket=79,
                    next_bucket=64,
                    distance_to_next_bucket=1.4,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KLAX", heating_path="peak_locked")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KLAX",
                    weather_trust_verdict="late_weather_context_only",
                    weather_impact_score=-1.75,
                )
            ]
        },
    )
    write_json(confidence, {"rows": [confidence_row("KLAX", core_confidence="core_blocked_late")]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["bucket_posture"] == "weather_context_only"
    assert row["best_bucket"] == 63
    assert row["next_bucket_probability"] > 0
    assert "peak_lock_current_bucket:63" in row["adjustment_notes"]


def test_bucket_probability_core_peak_locked_separates_observed_primary_from_runner(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "EFHK",
                    city="Helsinki",
                    current_bucket=24,
                    day_max_bucket=24,
                    forecast_bucket=23,
                    next_bucket=25,
                    distance_to_next_bucket=1.0,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("EFHK", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("EFHK", weather_trust_verdict="late_weather_context_only", weather_impact_score=0.5)]})
    write_json(confidence, {"rows": [confidence_row("EFHK", core_confidence="core_blocked_late", core_confidence_score=5)]})
    write_json(herbie, {"surfaces": []})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    assert row["best_bucket"] == 24
    assert row["runner_gap"] >= 0.12
    assert row["probabilities"]["24"] > row["probabilities"]["23"]
    assert row["probabilities"]["24"] > row["probabilities"]["25"]
    assert "peak_lock_runner_caution:25" in row["adjustment_notes"]


def test_bucket_probability_core_peak_locked_drops_far_lower_tail_and_adds_local_neighbor(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "LLBG",
                    city="Tel Aviv",
                    current_bucket=28,
                    day_max_bucket=32,
                    forecast_bucket=32,
                    next_bucket=33,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("LLBG", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("LLBG", weather_trust_verdict="late_weather_context_only", weather_impact_score=1.5)]})
    write_json(confidence, {"rows": [confidence_row("LLBG", core_confidence="core_blocked_late")]})
    write_json(herbie, {"surfaces": [{"icao": "LLBG", "probabilities": {"26": 0.08, "32": 0.55, "33": 0.30}}]})

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    probs = payload["rows"][0]["probabilities"]
    assert "26" not in probs
    assert {"31", "32", "33"} <= set(probs)


def test_bucket_probability_core_peak_locked_decays_far_lower_herbie_tail(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    confidence = tmp_path / "confidence.json"
    herbie = tmp_path / "herbie.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "LTFM",
                    city="Istanbul",
                    current_bucket=24,
                    day_max_bucket=24,
                    forecast_bucket=24,
                    next_bucket=25,
                    distance_to_next_bucket=1.0,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("LTFM", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("LTFM", weather_trust_verdict="late_weather_context_only", weather_impact_score=0.0)]})
    write_json(confidence, {"rows": [confidence_row("LTFM", core_confidence="core_bucket_hold_watch", core_confidence_score=48)]})
    write_json(
        herbie,
        {
            "surfaces": [
                {
                    "icao": "LTFM",
                    "probabilities": {"22": 0.335121, "23": 0.251963, "24": 0.092956, "25": 0.016997},
                }
            ]
        },
    )

    payload = bpcb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        core_confidence_json=confidence,
        herbie_prob_json=herbie,
    )

    row = payload["rows"][0]
    probs = row["probabilities"]
    assert row["best_bucket"] == 24
    assert probs["24"] > probs["23"]
    assert probs["24"] > probs["22"]
    assert probs["22"] < 0.12
    assert row["surface_width"] <= 3
    assert "peak_lock_current_bucket:24" in row["adjustment_notes"]
