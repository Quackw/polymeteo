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
