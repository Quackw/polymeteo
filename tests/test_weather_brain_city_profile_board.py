import json
from pathlib import Path

from scripts import weather_brain_city_profile_board as profile


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, temp_rows: list[dict], weather_rows: list[dict], heat_rows: list[dict] | None = None, probability_rows: list[dict] | None = None) -> dict:
    temp = tmp_path / "temp.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    probability = tmp_path / "probability.json"
    write_json(temp, {"rows": temp_rows})
    write_json(weather, {"rows": weather_rows})
    write_json(heat, {"rows": heat_rows or []})
    write_json(probability, {"rows": probability_rows or []})
    return profile.build_payload(
        temperature_core_json=temp,
        weather_impact_json=weather,
        heating_path_json=heat,
        bucket_probability_json=probability,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )


def test_city_profile_marks_miami_as_humid_marine_upper_chase_caution(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp_rows=[{"icao": "KMIA", "city": "Miami", "local_date": "2026-06-04"}],
        weather_rows=[
            {
                "icao": "KMIA",
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "no_precip_signal",
                "missing_variable_count": 0,
            }
        ],
        heat_rows=[{"icao": "KMIA", "heating_path": "accelerating"}],
        probability_rows=[{"icao": "KMIA", "surface_concentration": "surface_concentrated"}],
    )

    row = payload["rows"][0]
    assert row["moisture_profile"] == "humid"
    assert row["water_proximity"] == "coastal_or_marine"
    assert row["cloud_behavior"] == "current_cloud_cap"
    assert row["bucket_behavior"] == "upper_bucket_requires_clear_dry_breakout"
    assert row["head_bias"] == "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout"


def test_city_profile_marks_buckley_as_fast_continental(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp_rows=[{"icao": "KBKF", "city": "Denver", "local_date": "2026-06-04"}],
        weather_rows=[
            {
                "icao": "KBKF",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
                "warm_rate_60m_c_h": 3.0,
                "missing_variable_count": 0,
            }
        ],
        heat_rows=[{"icao": "KBKF", "heating_path": "accelerating"}],
        probability_rows=[{"icao": "KBKF", "surface_concentration": "surface_watchable"}],
    )

    row = payload["rows"][0]
    assert row["moisture_profile"] == "dry"
    assert row["water_proximity"] == "inland"
    assert row["thermal_style"] == "fast_continental_heating"
    assert row["head_bias"] == "do_not_overweight_single_cloud_cap_against_fast_heating"


def test_city_profile_marks_qingdao_as_humid_marine_city(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        temp_rows=[{"icao": "ZSQD", "city": "Qingdao", "local_date": "2026-06-05"}],
        weather_rows=[
            {
                "icao": "ZSQD",
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "no_precip_signal",
                "missing_variable_count": 0,
            }
        ],
        heat_rows=[{"icao": "ZSQD", "heating_path": "building"}],
        probability_rows=[{"icao": "ZSQD", "surface_concentration": "surface_watchable"}],
    )

    row = payload["rows"][0]
    assert row["moisture_profile"] == "humid"
    assert row["water_proximity"] == "coastal_or_marine"
    assert row["bucket_behavior"] == "upper_bucket_requires_clear_dry_breakout"


def test_registry_mode_keeps_all_registered_cities_and_marks_peak_evidence(tmp_path: Path) -> None:
    payload = profile.build_payload(
        temperature_core_json=tmp_path / "missing_temp.json",
        weather_impact_json=tmp_path / "missing_weather.json",
        heating_path_json=tmp_path / "missing_heat.json",
        bucket_probability_json=tmp_path / "missing_probability.json",
        include_registry=True,
        generated_at_utc="2026-08-03T12:00:00+00:00",
    )
    assignments = profile.read_station_assignments().get("STATIONS")
    assert isinstance(assignments, dict)
    assert payload["summary"]["rows"] == len(assignments)
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert "MPMG" in by_icao
    assert by_icao["HKO"]["peak_evidence_tier"] == "regional_or_static_prior"
    assert by_icao["KATL"]["peak_evidence_tier"] == "measured_moderate"
    assert by_icao["HKO"]["peak_advisory_decision_influence"] is False
