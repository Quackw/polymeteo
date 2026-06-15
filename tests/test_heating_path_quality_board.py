from __future__ import annotations

import json
from pathlib import Path

from scripts import heating_path_quality_board as hpqb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def temp_row(icao: str = "RKSI", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Seoul",
        "local_date": "2026-06-02",
        "market_unit": "C",
        "current_temp_c": 27.0,
        "day_max_c": 27.0,
        "next_bucket": 28,
        "distance_to_next_bucket": 1.0,
        "hours_to_peak": 2.0,
        "required_rate_to_next_bucket": 0.5,
        "warm_rate_30m_c_h": 2.4,
        "warm_rate_60m_c_h": 1.6,
        "warm_rate_120m_c_h": 0.9,
        "temperature_phase": "morning_build",
        "day_state": "BUILDING",
        "thermal_class": "fast_warm",
        "core_verdict": "watch",
    }
    row.update(overrides)
    return row


def test_heating_path_board_marks_current_rehearsal_when_heat_path_is_active(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row()]})
    write_json(
        pre,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                    "price": 0.08,
                    "score": 91,
                }
            ]
        },
    )
    write_json(forward, {"rows": []})

    payload = hpqb.build_payload(
        temperature_core_json=temp,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
        generated_at_utc="2026-06-02T13:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["heating_path"] == "accelerating"
    assert row["early_signal_verdict"] == "early_rehearsal"
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["early_rehearsal_icaos"] == ["RKSI"]


def test_heating_path_board_blocks_after_peak_as_not_early(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "EPWA",
                    city="Warsaw",
                    closeout_mode=True,
                    temperature_phase="past_peak",
                    day_state="PEAK_LOCKED",
                    thermal_class="fast_warm+post_peak_stall",
                    hours_to_peak=0.0,
                )
            ]
        },
    )
    write_json(pre, {"rows": [{"icao": "EPWA", "verdict": "pre_helicopter_rehearsal_candidate"}]})
    write_json(forward, {"rows": []})

    payload = hpqb.build_payload(
        temperature_core_json=temp,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["heating_path"] == "peak_locked"
    assert row["early_signal_verdict"] == "not_early"
    assert "after_peak_or_closeout" in row["blockers"]


def test_heating_path_board_keeps_source_block_from_counting_early(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(temp, {"rows": [temp_row("KBKF", city="Denver", core_verdict="blocked_source")]})
    write_json(pre, {"rows": [{"icao": "KBKF", "verdict": "pre_helicopter_rehearsal_candidate"}]})
    write_json(forward, {"rows": []})

    payload = hpqb.build_payload(
        temperature_core_json=temp,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["early_signal_verdict"] == "not_early"
    assert "source_blocked" in row["blockers"]


def test_heating_path_board_does_not_force_peak_locked_for_pre_peak_post_peak_stall_composite(tmp_path: Path) -> None:
    temp = tmp_path / "temperature.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(
        temp,
        {
            "rows": [
                temp_row(
                    "SBGR",
                    city="Sao Paulo",
                    thermal_class="early_peak+post_peak_stall",
                    temperature_phase="morning_build",
                    day_state="BUILDING",
                    hours_to_peak=5.9,
                    post_peak_stall_h=0.0,
                    warm_rate_30m_c_h=0.9,
                    warm_rate_60m_c_h=0.7,
                    warm_rate_120m_c_h=0.4,
                )
            ]
        },
    )
    write_json(pre, {"rows": [{"icao": "SBGR", "verdict": "pre_helicopter_watch"}]})
    write_json(forward, {"rows": []})

    payload = hpqb.build_payload(
        temperature_core_json=temp,
        pre_helicopter_json=pre,
        forward_closeout_json=forward,
    )

    row = payload["rows"][0]
    assert row["heating_path"] == "building"
    assert row["early_signal_verdict"] == "early_watch"
    assert "after_peak_or_closeout" not in row["blockers"]
    assert "stall_detected" not in row["blockers"]
