from __future__ import annotations

import json
from pathlib import Path

from scripts import core_confidence_board as ccb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def temp_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Toronto",
        "local_date": "2026-06-02",
        "core_verdict": "watch",
        "distance_to_next_bucket": 0.8,
        "hours_to_peak": 3.5,
        "warm_rate_60m_c_h": 2.4,
    }
    row.update(overrides)
    return row


def heat_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "heating_path": "accelerating",
        "early_signal_verdict": "weather_core_watch",
    }
    row.update(overrides)
    return row


def weather_row(icao: str = "CYYZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "weather_trust_verdict": "supports_early_heating_path",
        "weather_impact": "weather_supports_heating",
        "weather_impact_score": 2.5,
    }
    row.update(overrides)
    return row


def test_core_confidence_high_when_weather_and_heating_agree(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row()]})
    write_json(heat, {"rows": [heat_row()]})
    write_json(weather, {"rows": [weather_row()]})
    write_json(pre, {"rows": [{"icao": "CYYZ", "verdict": "pre_helicopter_rehearsal_candidate", "price": 0.12}]})
    write_json(forward, {"rows": []})

    payload = ccb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["core_confidence"] == "core_confidence_high"
    assert row["next_action"] == "watch_for_forward_clean_or_manual_review"
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["weather_first_signal_ready"] == ["CYYZ"]


def test_core_confidence_blocks_source_before_score(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row("KBKF", core_verdict="blocked_source")]})
    write_json(heat, {"rows": [heat_row("KBKF")]})
    write_json(weather, {"rows": [weather_row("KBKF")]})
    write_json(pre, {"rows": []})
    write_json(forward, {"rows": []})

    payload = ccb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["core_confidence"] == "core_blocked_source"
    assert row["next_action"] == "source_repair_before_any_money"


def test_core_confidence_blocks_late_path(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row("EPWA", core_verdict="blocked_late")]})
    write_json(heat, {"rows": [heat_row("EPWA", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("EPWA")]})
    write_json(pre, {"rows": []})
    write_json(forward, {"rows": []})

    payload = ccb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["core_confidence"] == "core_blocked_late"
    assert row["next_action"] == "late_context_only"


def test_core_confidence_promotes_peak_locked_primary_hold_watch(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "RJTT",
                    city="Tokyo",
                    core_verdict="blocked_late",
                    current_bucket=20,
                    day_max_bucket=20,
                    forecast_bucket=20,
                    source_grade="C",
                )
            ]
        },
    )
    write_json(heat, {"rows": [heat_row("RJTT", heating_path="peak_locked")]})
    write_json(weather, {"rows": [weather_row("RJTT", weather_trust_verdict="late_weather_context_only", weather_impact_score=-0.5)]})
    write_json(pre, {"rows": []})
    write_json(forward, {"rows": []})

    payload = ccb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["core_confidence"] == "core_bucket_hold_watch"
    assert row["next_action"] == "bucket_hold_market_catchup_watch"
    assert "RJTT" in payload["summary"]["bucket_hold_watch_icaos"]


def test_core_confidence_low_when_weather_warns_but_path_is_active(tmp_path: Path) -> None:
    temp = tmp_path / "temp.json"
    heat = tmp_path / "heat.json"
    weather = tmp_path / "weather.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row("KMIA", distance_to_next_bucket=0.7)]})
    write_json(heat, {"rows": [heat_row("KMIA")]})
    write_json(
        weather,
        {
            "rows": [
                weather_row(
                    "KMIA",
                    weather_trust_verdict="weather_warns_against_bucket_chase",
                    weather_impact="weather_suppresses_heating",
                    weather_impact_score=-3.0,
                )
            ]
        },
    )
    write_json(pre, {"rows": [{"icao": "KMIA", "verdict": "pre_helicopter_watch", "price": 0.08}]})
    write_json(forward, {"rows": []})

    payload = ccb.build_payload(
        temperature_core_json=temp,
        heating_path_json=heat,
        weather_impact_json=weather,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["core_confidence"] == "core_confidence_low"
    assert "weather_warns_against_bucket_chase" in row["blockers"]
