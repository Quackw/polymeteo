from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_variable_impact_board as wvib


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def temp_row(icao: str = "KMIA", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Miami",
        "local_date": "2026-06-02",
        "current_temp_c": 28.0,
        "distance_to_next_bucket": 0.8,
        "hours_to_peak": 4.0,
        "warm_rate_60m_c_h": 2.2,
    }
    row.update(overrides)
    return row


def heat_row(icao: str = "KMIA", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "heating_path": "accelerating",
        "early_signal_verdict": "weather_core_watch",
    }
    row.update(overrides)
    return row


def test_weather_variables_support_active_heating_path(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row()]})
    write_json(heat, {"rows": [heat_row()]})
    write_json(
        day,
        {
            "KMIA": {
                "last_good_metar_raw": "KMIA 021300Z 09004KT 10SM FEW030 28/10 Q1014",
                "last_source_qc_info": {"metar_age_min": 8, "freshness_score": 0.9},
            }
        },
    )

    payload = wvib.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        day_state_json=day,
        generated_at_utc="2026-06-02T13:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["weather_trust_verdict"] == "supports_early_heating_path"
    assert row["weather_impact"] == "weather_supports_heating"
    assert row["cloud_signal"] == "clear_heating_support"
    assert row["moisture_signal"] == "dry_air_heating_support"
    assert row["money_allowed_by_this_report"] is False


def test_cavok_metar_counts_as_clear_cloud_support(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row("LEMD", city="Madrid", current_temp_c=21.0)]})
    write_json(heat, {"rows": [heat_row("LEMD", heating_path="accelerating")]})
    write_json(
        day,
        {
            "LEMD": {
                "last_good_metar_raw": "LEMD 150800Z 10001KT CAVOK 21/14 Q1017 NOSIG",
                "last_source_qc_info": {"metar_age_min": 14, "freshness_score": 0.84},
            }
        },
    )

    payload = wvib.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        day_state_json=day,
        generated_at_utc="2026-06-15T08:15:00+00:00",
    )

    row = payload["rows"][0]
    assert row["raw_metar_present"] is True
    assert row["cloud_signal"] == "clear_heating_support"
    assert row["cloud_reason"] == "clear sky token CAVOK"


def test_weather_variable_board_carries_source_quality_flags(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row("MMMX", city="Mexico City", current_temp_c=17.0)]})
    write_json(heat, {"rows": [heat_row("MMMX", heating_path="building")]})
    write_json(
        day,
        {
            "MMMX": {
                "last_good_metar_raw": "MMMX 150741Z 00000KT 8SM SCT220 17/11 A3036 NOSIG",
                "last_source_qc_info": {
                    "metar_age_min": 41,
                    "freshness_score": 0.47,
                    "source_quality_grade": "D",
                    "source_quality_reason": "quality grade degraded: airport METAR is stale",
                    "source_conflict_flags": ["nowcast_conflict", "taf_conflict"],
                    "stale_flags": ["stale_metar"],
                    "observation_trust_score": 0.42,
                },
            }
        },
    )

    payload = wvib.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        day_state_json=day,
        generated_at_utc="2026-06-15T08:30:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_quality_grade"] == "D"
    assert row["source_quality_reason"] == "quality grade degraded: airport METAR is stale"
    assert row["source_conflict_flags"] == ["nowcast_conflict", "taf_conflict"]
    assert row["stale_flags"] == ["stale_metar"]
    assert row["observation_trust_score"] == 0.42


def test_weather_variables_warn_against_bucket_chase(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row("EPWA", city="Warsaw", current_temp_c=22.0)]})
    write_json(heat, {"rows": [heat_row("EPWA", heating_path="building")]})
    write_json(
        day,
        {
            "EPWA": {
                "last_good_metar_raw": "EPWA 021300Z 25022G31KT 4000 RA BKN012 OVC030 22/20 Q1002",
                "last_source_qc_info": {"metar_age_min": 5, "freshness_score": 0.85},
            }
        },
    )

    payload = wvib.build_payload(temperature_core_json=temp, heating_path_json=heat, day_state_json=day)

    row = payload["rows"][0]
    assert row["weather_trust_verdict"] == "weather_warns_against_bucket_chase"
    assert row["weather_impact"] == "weather_suppresses_heating"
    assert row["precip_signal"] == "precip_heating_block"


def test_single_cloud_cap_does_not_veto_fast_accelerating_path(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "KORD",
                    city="Chicago",
                    current_temp_c=21.0,
                    warm_rate_60m_c_h=2.89,
                    hours_to_peak=5.9,
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("KORD", heating_path="accelerating")]})
    write_json(
        day,
        {
            "KORD": {
                "last_good_metar_raw": "KORD 041300Z 22005KT 10SM BKN025 21/10 A2992",
                "last_source_qc_info": {"metar_age_min": 3, "freshness_score": 0.87},
            }
        },
    )

    payload = wvib.build_payload(temperature_core_json=temp, heating_path_json=heat, day_state_json=day)

    row = payload["rows"][0]
    assert row["weather_impact_score"] == -1.0
    assert row["cloud_signal"] == "cloud_suppression"
    assert row["moisture_signal"] == "neutral_moisture"
    assert row["precip_signal"] == "no_precip_signal"
    assert row["weather_trust_verdict"] == "weather_context_watch"


def test_cloud_plus_humid_air_still_warns_against_bucket_chase(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row("KMIA", city="Miami", current_temp_c=26.0, warm_rate_60m_c_h=2.6, hours_to_peak=5.6)]})
    write_json(heat, {"rows": [heat_row("KMIA", heating_path="accelerating")]})
    write_json(
        day,
        {
            "KMIA": {
                "last_good_metar_raw": "KMIA 041300Z 07009KT 10SM FEW020 FEW040 OVC080 26/22 A3001",
                "last_source_qc_info": {"metar_age_min": 49, "freshness_score": 0.44},
            }
        },
    )

    payload = wvib.build_payload(temperature_core_json=temp, heating_path_json=heat, day_state_json=day)

    row = payload["rows"][0]
    assert row["cloud_signal"] == "cloud_suppression"
    assert row["moisture_signal"] == "humid_heating_suppression"
    assert row["weather_trust_verdict"] == "weather_warns_against_bucket_chase"


def test_weather_variables_report_missing_inputs(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    write_json(temp, {"rows": [temp_row("CYYZ", city="Toronto")]})
    write_json(heat, {"rows": [heat_row("CYYZ", heating_path="accelerating")]})
    write_json(day, {"CYYZ": {}})

    payload = wvib.build_payload(temperature_core_json=temp, heating_path_json=heat, day_state_json=day)

    row = payload["rows"][0]
    assert row["weather_trust_verdict"] == "insufficient_weather_variables"
    assert row["missing_variable_count"] == 3


def test_weather_variables_fall_back_to_hourly_archive(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    archive_dir = tmp_path / "analysis"
    archive_dir.mkdir()
    (archive_dir / "KLAX_hourly_archive.csv").write_text(
        "\n".join(
            [
                "icao,city,timestamp_utc,timestamp_local,temp_c,dewpoint_c,wind_speed_kt,wind_dir_deg,pressure_hpa,visibility_m,cloud_cover_category,weather_codes,raw_metar,source",
                "KLAX,Los Angeles,2026-05-27T19:53:00Z,2026-05-27 12:53 PDT,19.4,10.0,9.0,250,1014.2,16093,FEW,M,KLAX 271953Z 25009KT 10SM FEW025 19/10 A2995,IEM_ASOS",
            ]
        ),
        encoding="utf-8",
    )
    write_json(temp, {"rows": [temp_row("KLAX", city="Los Angeles", local_date="2026-05-27", current_temp_c=None)]})
    write_json(heat, {"rows": [heat_row("KLAX", heating_path="accelerating")]})
    write_json(day, {"KLAX": {}})

    payload = wvib.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        day_state_json=day,
        hourly_archive_dir=archive_dir,
    )

    row = payload["rows"][0]
    assert row["weather_source"] == "hourly_archive"
    assert row["raw_metar_present"] is True
    assert row["missing_variable_count"] == 0
    assert row["weather_trust_verdict"] in {"supports_early_heating_path", "weather_context_watch"}


def test_weather_variables_report_hourly_archive_date_gap(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    heat = tmp_path / "heat.json"
    day = tmp_path / "day.json"
    archive_dir = tmp_path / "analysis"
    archive_dir.mkdir()
    (archive_dir / "KLAX_hourly_archive.csv").write_text(
        "\n".join(
            [
                "icao,city,timestamp_utc,timestamp_local,temp_c,dewpoint_c,wind_speed_kt,wind_dir_deg,pressure_hpa,visibility_m,cloud_cover_category,weather_codes,raw_metar,source",
                "KLAX,Los Angeles,2026-05-26T19:53:00Z,2026-05-26 12:53 PDT,19.4,10.0,9.0,250,1014.2,16093,FEW,M,KLAX 261953Z 25009KT 10SM FEW025 19/10 A2995,IEM_ASOS",
            ]
        ),
        encoding="utf-8",
    )
    write_json(temp, {"rows": [temp_row("KLAX", city="Los Angeles", local_date="2026-05-27", current_temp_c=None)]})
    write_json(heat, {"rows": [heat_row("KLAX", heating_path="accelerating")]})
    write_json(day, {"KLAX": {}})

    payload = wvib.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        day_state_json=day,
        hourly_archive_dir=archive_dir,
    )

    row = payload["rows"][0]
    assert row["weather_source"] == "hourly_archive_date_gap"
    assert row["missing_variable_count"] == 3
    assert row["weather_trust_verdict"] == "insufficient_weather_variables"
