from __future__ import annotations

import json
from pathlib import Path

from trading.project_auto_trading_bot import good_trade_detector
from core.project_thermal_core import annotate_row, build_thermal_core_snapshot, thermal_core_live_blockers


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_thermal_core_detects_post_peak_no_and_c_unit(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    write_jsonl(
        feature_log,
        [
            {
                "icao": "LLBG",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T05:00:00Z",
                "current_temp_c": 24.0,
                "day_max_c": 24.0,
                "model_max_avg_c": 26.0,
                "predicted_max_c": 26.0,
            },
            {
                "icao": "LLBG",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T06:00:00Z",
                "current_temp_c": 26.0,
                "day_max_c": 26.0,
                "model_max_avg_c": 26.0,
                "predicted_max_c": 26.0,
            },
            {
                "icao": "LLBG",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T07:30:00Z",
                "current_temp_c": 25.0,
                "day_max_c": 26.0,
                "model_max_avg_c": 26.0,
                "predicted_max_c": 26.0,
            },
        ],
    )
    day_state.write_text(json.dumps({"LLBG": {"last_source_qc_info": {"quality": "B"}}}), encoding="utf-8")

    row = annotate_row(
        {
            "icao": "LLBG",
            "local_date": "2026-05-20",
            "bucket_c": 27,
            "side": "NO",
            "yes_probability": 0.44,
        },
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert row["market_unit"] == "C"
    assert row["actual_market_bucket"] == 26
    assert row["thermal_core_label"] == "post_peak_upper_NO"
    assert row["thermal_core_trade_permission"] == "supports_live_no"
    assert not thermal_core_live_blockers(row)


def test_thermal_core_separates_us_f_bucket_from_c_physics(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KAUS",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T16:00:00Z",
                "current_temp_c": 24.0,
                "day_max_c": 24.0,
            },
            {
                "icao": "KAUS",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T17:00:00Z",
                "current_temp_c": 27.0,
                "day_max_c": 27.0,
            },
            {
                "icao": "KAUS",
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T18:00:00Z",
                "current_temp_c": 28.0,
                "day_max_c": 28.0,
            },
        ],
    )
    day_state.write_text(json.dumps({"KAUS": {"last_source_qc_info": {"quality": "B"}}}), encoding="utf-8")

    row = annotate_row(
        {
            "icao": "KAUS",
            "local_date": "2026-05-20",
            "bucket_c": 82,
            "side": "YES",
            "yes_probability": 0.25,
        },
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert row["market_unit"] == "F"
    assert row["thermal_core_day_max_c"] == 28.0
    assert row["actual_market_bucket"] == 82
    assert row["thermal_core_label"] == "confirmed_bucket_lag"


def test_good_trade_detector_blocks_source_conflict_even_when_no_signal_looks_good() -> None:
    order = {
        "icao": "RKPK",
        "bucket_c": 22,
        "side": "NO",
        "edge_pct": -80,
        "no_price": 0.05,
        "confidence": "medium",
        "priority": "high",
        "trust_level": "medium",
        "operator_action": "NO review upper-neighbor",
        "thermal_core_label": "source_conflict_block",
        "thermal_core_trade_permission": "live_block",
    }

    verdict = good_trade_detector(order)

    assert verdict["status"] == "block"
    assert "thermal_core:source_conflict_block" in verdict["blockers"]


def test_good_trade_detector_keeps_thermal_core_generator_shadow_until_review() -> None:
    order = {
        "icao": "LEMD",
        "bucket_c": 30,
        "side": "NO",
        "edge_pct": -55,
        "no_price": 0.08,
        "confidence": "medium",
        "priority": "high",
        "trust_level": "medium",
        "operator_action": "THERMAL CORE post_peak_upper_NO",
        "source": "thermal_core_candidate_generator",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "supports_live_no",
        "scanner_live_eligible": False,
    }

    verdict = good_trade_detector(order)

    assert verdict["status"] == "block"
    assert "thermal_core:shadow_until_quote_and_closeout_review" in verdict["blockers"]


def test_thermal_core_blocks_live_when_actual_temperature_is_stale() -> None:
    order = {
        "icao": "LFPB",
        "bucket_c": 25,
        "side": "NO",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "supports_live_no",
        "thermal_core_actual_temp_age_min": 61.0,
        "market_unit": "C",
        "actual_market_bucket": 24,
    }

    blockers = thermal_core_live_blockers(order)

    assert "thermal_core:actual_temp_stale_for_live:61.0m>60.0m" in blockers


def test_thermal_core_blocks_hko_degraded_passport_for_live() -> None:
    order = {
        "icao": "HKO",
        "bucket_c": 29,
        "side": "NO",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "supports_live_no",
        "thermal_core_city_passport_status": "degraded_actual_bucket_required",
        "market_unit": "C",
        "actual_market_bucket": 28,
    }

    blockers = thermal_core_live_blockers(order)

    assert "thermal_core:city_passport_degraded_actual_bucket_required" in blockers


def test_thermal_core_uses_day_state_metar_when_feature_rows_absent(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    feature_log.write_text("", encoding="utf-8")
    day_state.write_text(
        json.dumps(
            {
                "LLBG": {
                    "date": "2026-05-21",
                    "day_max": 27.0,
                    "forecast_max_c": 28.0,
                    "last_good_metar_at": "2026-05-21T08:00:00Z",
                    "last_good_metar": {"temp_c": 26.5},
                }
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_thermal_core_snapshot(
        icao="LLBG",
        local_date="2026-05-21",
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert snapshot["thermal_core_available"] is True
    assert snapshot["thermal_core_trace_source"] == "day_state_metar"
    assert snapshot["thermal_core_current_c"] == 26.5
    assert snapshot["thermal_core_day_max_c"] == 27.0


def test_thermal_core_reads_runtime_source_qc_field_names(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    write_jsonl(
        feature_log,
        [
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T02:00:00Z",
                "current_temp_c": 24.0,
                "day_max_c": 24.0,
            },
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T03:00:00Z",
                "current_temp_c": 25.0,
                "day_max_c": 25.0,
            },
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T04:00:00Z",
                "current_temp_c": 23.0,
                "day_max_c": 25.0,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "ZSPD": {
                    "last_source_qc_info": {
                        "source_quality_grade": "C",
                        "source_conflict_flags": ["closeout_mode", "nowcast_conflict"],
                    },
                    "last_good_metar": {
                        "cloud_cover_category": "SCT",
                        "wind_kt": 10,
                        "phenomena": [],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_thermal_core_snapshot(
        icao="ZSPD",
        local_date="2026-05-21",
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert "Q=C" in snapshot["thermal_core_source_risk"]
    assert "closeout_mode" in snapshot["thermal_core_source_risk"]
    assert "nowcast_conflict" in snapshot["thermal_core_source_risk"]
    assert "wind 10kt" in snapshot["thermal_core_weather_condition"]


def test_thermal_core_prefers_current_day_state_max_over_stale_feature_max(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    write_jsonl(
        feature_log,
        [
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-20T16:20:00Z",
                "current_temp_c": 23.0,
                "day_max_c": 27.0,
            },
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T02:56:00Z",
                "current_temp_c": 25.0,
                "day_max_c": 25.0,
            },
            {
                "icao": "ZSPD",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T08:30:00Z",
                "current_temp_c": 23.0,
                "day_max_c": 25.0,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "ZSPD": {
                    "date": "2026-05-21",
                    "day_max": 25.0,
                    "day_max_time_local": "10:56",
                    "day_max_time_unknown": False,
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "B"},
                }
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_thermal_core_snapshot(
        icao="ZSPD",
        local_date="2026-05-21",
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert snapshot["thermal_core_day_max_c"] == 25.0
    assert snapshot["thermal_core_peak_local"] == "10:56"
    assert "post_peak_stall" in snapshot["thermal_core_class"]
