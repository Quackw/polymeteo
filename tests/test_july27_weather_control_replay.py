"""Permanent cutoff-safe weather controls reconstructed from July screenshots."""

from datetime import datetime, timezone
import json

from analysis.aviation_weather_decision import (
    AviationWeatherSnapshot,
    evaluate_aviation_weather,
)
from scripts.parallel_paper_portfolios import (
    fifth_compatibility,
    fifth_management_updates,
    fifth_weather_index,
    latest_before,
)


def weather_snapshot(city, icao, observed_at, **changes):
    values = {
        "city": city,
        "icao": icao,
        "local_date": "2026-07-27",
        "observed_at_utc": observed_at,
        "source_cutoff_utc": observed_at,
        "source_age_minutes": 2,
        "current_temp_c": 26,
        "observed_max_c": 26,
        "remaining_gain_c": 1,
        "trend_30m_c": .4,
        "trend_60m_c": .5,
        "cloud_category": "FEW",
        "shortwave_wm2": 650,
        "humidity_pct": 55,
        "dew_point_c": 15,
        "wind_speed_kt": 8,
        "precip_mm_h": 0,
        "cape_jkg": 100,
        "lifted_index": 1,
        "t850_c": 15,
        "minutes_to_window_end": 90,
    }
    values.update(changes)
    return AviationWeatherSnapshot(**values)


def paper_position(city, bucket, low, high):
    return {
        "city": city,
        "market_date": "2026-07-27",
        "side": "YES",
        "bucket": bucket,
        "bucket_low": low,
        "bucket_high": high,
        "unit": "C",
    }


def journal_weather(snapshot, decision, recorded_at):
    return {
        "icao": snapshot.icao,
        "local_date": snapshot.local_date,
        "recorded_at_utc": recorded_at,
        "weather_snapshot": snapshot.__dict__,
        "decision": decision.to_dict(),
    }


def test_munich_factual_heating_reaches_paper_hold_before_later_27c():
    at_1320 = weather_snapshot(
        "Munich", "EDDM", "2026-07-26T13:20:00+00:00",
        local_date="2026-07-26",
        current_temp_c=26,
        observed_max_c=26,
        remaining_gain_c=1,
        trend_30m_c=.4,
    )
    first = evaluate_aviation_weather(at_1320)
    assert first.verdict == "HEATING_CONTINUES"
    assert first.paper_management_advisory == "protect_hold_lane"
    assert at_1320.observed_max_c == 26

    allocated, reason, diagnostics = fifth_compatibility(
        {
            **paper_position("Munich", 27, 26.5, 27.5),
            "market_date": "2026-07-26",
        },
        journal_weather(at_1320, first, "2026-07-26T13:21:00+00:00"),
        1,
    )
    assert allocated
    assert reason == "fifth_layer_compatible"
    assert diagnostics["paper_management"]["advisory"] == "protect_hold_lane"
    assert diagnostics["paper_management"]["close_permission"] is False

    # The later observation is evaluated separately and never mutates 13:20.
    at_1350 = weather_snapshot(
        "Munich", "EDDM", "2026-07-26T13:50:00+00:00",
        local_date="2026-07-26",
        current_temp_c=27,
        observed_max_c=27,
        remaining_gain_c=.2,
    )
    evaluate_aviation_weather(at_1350)
    assert at_1320.observed_max_c == 26
    assert at_1350.observed_max_c == 27
    updates = fifth_management_updates(
        [
            journal_weather(
                at_1320, first, "2026-07-26T13:21:00+00:00"
            ),
            journal_weather(
                at_1350,
                evaluate_aviation_weather(at_1350),
                "2026-07-26T13:51:00+00:00",
            ),
        ],
        datetime(2026, 7, 26, 13, 0, tzinfo=timezone.utc),
    )
    assert len(updates) == 2
    assert updates[0]["paper_management_advisory"] == "protect_hold_lane"
    assert updates[0]["close_permission"] is False
    assert updates[0]["weather_facts_used"]["observed_max_c"] == 26
    assert updates[1]["weather_facts_used"]["observed_max_c"] == 27


def test_guangzhou_recovery_after_shower_is_not_sustained_cooling():
    after_shower = weather_snapshot(
        "Guangzhou", "ZGGG", "2026-07-27T04:30:00+00:00",
        current_temp_c=30,
        observed_max_c=30,
        remaining_gain_c=2,
        trend_30m_c=1,
        trend_60m_c=.2,
        shortwave_wm2=652,
        shortwave_change_30m_wm2=160,
        precip_mm_h=.3,
        phenomena=("-TSRA",),
    )
    recovery = evaluate_aviation_weather(after_shower)
    assert recovery.verdict != "COOLING_STARTED"
    assert "transient_convective_dip_recovering" in recovery.diagnostic_flags
    assert recovery.paper_management_advisory in {
        "protect_hold_lane",
        "keep_hold_lane_open_for_next_observation",
    }

    at_1300_local = weather_snapshot(
        "Guangzhou", "ZGGG", "2026-07-27T05:00:00+00:00",
        current_temp_c=32,
        observed_max_c=32,
        remaining_gain_c=.4,
        trend_30m_c=2,
        shortwave_wm2=831,
        shortwave_change_30m_wm2=179,
    )
    confirmed = evaluate_aviation_weather(at_1300_local)
    assert at_1300_local.observed_max_c == 32
    assert confirmed.verdict == "HEATING_CONTINUES"
    assert after_shower.observed_max_c == 30


def test_shenzhen_brief_dip_does_not_lock_false_past_peak_before_31c():
    brief_dip = weather_snapshot(
        "Shenzhen", "ZGSZ", "2026-07-27T04:30:00+00:00",
        day_state="STALLING",
        temperature_phase="past_peak",
        current_temp_c=30,
        observed_max_c=30,
        remaining_gain_c=1,
        trend_30m_c=-.4,
        trend_60m_c=.2,
        shortwave_wm2=650,
        cloud_category="FEW",
    )
    early = evaluate_aviation_weather(brief_dip)
    assert early.verdict != "COOLING_STARTED"
    assert "brief_temperature_dip_not_sustained_cooling" in (
        early.diagnostic_flags
    )
    assert early.paper_management_advisory in {
        "protect_hold_lane",
        "keep_hold_lane_open_for_next_observation",
    }

    later_31 = weather_snapshot(
        "Shenzhen", "ZGSZ", "2026-07-27T05:00:00+00:00",
        current_temp_c=31,
        observed_max_c=31,
        remaining_gain_c=.2,
        trend_30m_c=1,
    )
    evaluate_aviation_weather(later_31)
    assert brief_dip.observed_max_c == 30
    assert later_31.observed_max_c == 31


def test_hong_kong_settlement_station_never_reads_vhhh_trace(tmp_path):
    path = tmp_path / "fifth.jsonl"
    rows = [
        {
            "icao": "HKO",
            "local_date": "2026-07-27",
            "recorded_at_utc": "2026-07-27T05:00:00+00:00",
            "weather_snapshot": {
                "source_age_minutes": 2,
                "source_conflict": False,
                "source_conflict_severity": "none",
                "observed_max_c": 28,
            },
            "decision": {
                "verdict": "HEATING_LIMITED",
                "recommended_gate": "limit_to_current_bucket",
                "hard_blocks": [],
            },
        },
        {
            "icao": "VHHH",
            "local_date": "2026-07-27",
            "recorded_at_utc": "2026-07-27T05:01:00+00:00",
            "weather_snapshot": {
                "source_age_minutes": 2,
                "source_conflict": False,
                "source_conflict_severity": "none",
                "observed_max_c": 30,
            },
            "decision": {
                "verdict": "COOLING_STARTED",
                "recommended_gate": "block_next_degree",
                "hard_blocks": [],
            },
        },
    ]
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    index = fifth_weather_index(path)
    hko, _ = latest_before(
        index[("HKO", "2026-07-27")],
        datetime(2026, 7, 27, 5, 2, tzinfo=timezone.utc),
    )
    assert hko["weather_snapshot"]["observed_max_c"] == 28
    assert index[("VHHH", "2026-07-27")][0][
        "weather_snapshot"
    ]["observed_max_c"] == 30


def test_london_sustained_cloudy_cooling_remains_a_negative_control():
    london = weather_snapshot(
        "London", "EGLC", "2026-07-26T15:00:00+00:00",
        day_state="STALLING",
        temperature_phase="past_peak",
        current_temp_c=23,
        observed_max_c=24,
        remaining_gain_c=.1,
        trend_30m_c=-.6,
        trend_60m_c=-.8,
        cloud_category="OVC",
        shortwave_wm2=140,
        precip_mm_h=.5,
        phenomena=("RA",),
    )
    decision = evaluate_aviation_weather(london)
    assert decision.verdict == "COOLING_STARTED"
    assert "brief_temperature_dip_not_sustained_cooling" not in (
        decision.diagnostic_flags
    )
    assert decision.paper_management_advisory == "no_hold_override"
