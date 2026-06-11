from __future__ import annotations

from pathlib import Path

from scripts.thermal_core_live_corridor import build_payload, run_thermal_core_live_corridor


def row(**kwargs):
    base = {
        "icao": "LFPB",
        "city": "Paris",
        "local_date": "2026-05-21",
        "side": "NO",
        "bucket_c": 25.0,
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_live_review_verdict": "operator_review",
        "thermal_core_live_review_score": 92.0,
        "fresh_no_price": 0.08,
        "quote_status": "ok",
        "yes_token_id": "yes-token",
        "no_token_id": "no-token",
    }
    base.update(kwargs)
    return base

def test_pre_peak_stall_upper_no_is_shadow_corridor_not_live(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "EHAM",
              "city": "Amsterdam",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_live_review_verdict": "pre_peak_stall_review",
              "thermal_core_live_review_score": 72,
              "fresh_no_price": 0.28,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=input_json,
        models_stale=False,
        generated_at_utc="2026-05-23T12:00:00+00:00",
    )

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["pass_shadow_corridor"] == 1
    assert payload["rows"][0]["thermal_core_corridor_permission"] == "shadow_pre_peak_stall"
    assert "not_live_until_pre_peak_stall_closeout" in payload["rows"][0]["thermal_core_corridor_warnings"]


def test_pre_peak_stall_upper_no_infers_review_from_quote_gate(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "KDAL",
              "city": "Dallas",
              "side": "NO",
              "bucket_c": 84,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_review_eligible": true,
              "priority_score": 82,
              "fresh_no_price": 0.18,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=input_json,
        models_stale=False,
        generated_at_utc="2026-05-24T15:30:00+00:00",
    )

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["pass_shadow_corridor"] == 1
    assert payload["rows"][0]["thermal_core_corridor_permission"] == "shadow_pre_peak_stall"
    assert payload["rows"][0]["scanner_live_eligible"] is False


def test_pre_peak_stall_upper_no_uses_active_to_post_peak_window(tmp_path: Path) -> None:
    active_window_json = tmp_path / "active_windows.json"
    active_window_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "EHAM",
              "active_warm_start_hour": 8.0,
              "active_warm_end_hour": 13.0,
              "post_peak_review_start_hour": 15.0,
              "post_peak_review_end_hour": 18.0,
              "active_warm_window_local": "08:00-13:00",
              "post_peak_review_window_local": "15:00-18:00",
              "confidence": "high"
            }
          ]
        }
        """,
        encoding="utf-8",
    )
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "EHAM",
              "city": "Amsterdam",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_live_review_verdict": "pre_peak_stall_review",
              "thermal_core_live_review_score": 72,
              "thermal_core_last_local": "07:30",
              "fresh_no_price": 0.28,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            },
            {
              "icao": "EHAM",
              "city": "Amsterdam",
              "side": "NO",
              "bucket_c": 26,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_live_review_verdict": "pre_peak_stall_review",
              "thermal_core_live_review_score": 72,
              "thermal_core_last_local": "10:30",
              "fresh_no_price": 0.28,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            },
            {
              "icao": "EHAM",
              "city": "Amsterdam",
              "side": "NO",
              "bucket_c": 27,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_live_review_verdict": "pre_peak_stall_review",
              "thermal_core_live_review_score": 72,
              "thermal_core_last_local": "16:30",
              "fresh_no_price": 0.28,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, active_window_json=active_window_json, models_stale=False)
    by_bucket = {row["bucket_c"]: row for row in payload["rows"]}

    assert "active_window_too_early:pre_peak_stall_upper_NO:7.50<8.00" in by_bucket[25]["thermal_core_corridor_blockers"]
    assert by_bucket[26]["thermal_core_corridor_decision"] == "pass_shadow_corridor"
    assert "active_window_too_late:pre_peak_stall_upper_NO:16.50>15.00" in by_bucket[27]["thermal_core_corridor_blockers"]


def test_fast_warm_breakout_passes_only_touch_exit_corridor(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "LEMD",
              "city": "Madrid",
              "side": "YES",
              "bucket_c": 32,
              "thermal_core_label": "fast_warm_breakout",
              "thermal_core_live_review_verdict": "touch_exit_review",
              "thermal_core_live_review_score": 70,
              "thermal_core_last_local": "11:00",
              "thermal_core_warm_rate_60m_c_h": 3.6,
              "fresh_yes_price": 0.07,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_touch_exit_corridor"] == 1
    assert payload["rows"][0]["thermal_core_corridor_permission"] == "shadow_touch_exit"
    assert "needs_touch_exit_executor_before_live" in payload["rows"][0]["thermal_core_corridor_warnings"]


def test_source_conflict_blocks_live_corridor(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "ZSPD",
              "city": "Shanghai",
              "side": "NO",
              "bucket_c": 26,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 91,
              "thermal_core_class": "slow_warm+post_peak_stall",
              "thermal_core_last_local": "14:10",
              "thermal_core_peak_hour": 13.0,
              "thermal_core_post_peak_stall_h": 0.75,
              "thermal_core_source_risk": "source_conflict",
              "fresh_no_price": 0.05,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json)

    assert payload["summary"]["blocked"] == 1
    assert "thermal_source_conflict" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_stale_actual_temperature_blocks_live_corridor(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "LFPB",
              "city": "Paris",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 92,
              "thermal_core_class": "slow_warm+post_peak_stall",
              "thermal_core_last_local": "14:10",
              "thermal_core_peak_hour": 13.0,
              "thermal_core_post_peak_stall_h": 0.75,
              "thermal_core_actual_temp_age_min": 61,
              "fresh_no_price": 0.08,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["blocked"] == 1
    assert "actual_temp_stale_for_live:61.0m>60.0m" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_us_fahrenheit_post_peak_upper_no_blocks_before_local_afternoon(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "KDAL",
              "city": "Dallas",
              "side": "NO",
              "bucket_c": 80,
              "market_unit": "F",
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 96,
              "thermal_core_class": "slow_warm+early_peak+post_peak_stall+model_too_hot",
              "thermal_core_last_local": "05:08",
              "thermal_core_peak_hour": 5.0,
              "thermal_core_post_peak_stall_h": 0.5,
              "model_spread_c": 0.7,
              "fresh_no_price": 0.04,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["blocked"] == 1
    assert "post_peak_too_early_local:5.13<13.00" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_non_us_post_peak_upper_no_blocks_before_noon(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "EPWA",
              "city": "Warsaw",
              "side": "NO",
              "bucket_c": 24,
              "market_unit": "C",
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 80,
              "thermal_core_class": "slow_warm+early_peak+post_peak_stall",
              "thermal_core_last_local": "10:40",
              "thermal_core_peak_hour": 10.0,
              "thermal_core_post_peak_stall_h": 0.75,
              "model_spread_c": 0.7,
              "fresh_no_price": 0.12,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_live_corridor"] == 0
    assert "post_peak_too_early_local:10.67<12.00" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_post_peak_upper_no_requires_stall_proof(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "EPWA",
              "city": "Warsaw",
              "side": "NO",
              "bucket_c": 24,
              "market_unit": "C",
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 80,
              "thermal_core_class": "slow_warm+early_peak",
              "thermal_core_last_local": "14:00",
              "thermal_core_peak_hour": 10.0,
              "thermal_core_post_peak_stall_h": 0.0,
              "model_spread_c": 0.7,
              "fresh_no_price": 0.12,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_live_corridor"] == 0
    assert "post_peak_stall_not_confirmed" in payload["rows"][0]["thermal_core_corridor_blockers"]
    assert "post_peak_stall_too_short:0.00h<0.50h" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_too_late_price_is_learning_not_live(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "LFPB",
              "city": "Paris",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_live_review_verdict": "operator_review",
              "thermal_core_live_review_score": 92,
              "fresh_no_price": 0.001,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=False)

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["missed_repricing_too_late"] == 1
    assert payload["rows"][0]["opportunity_timing"] == "missed_repricing_too_late"
    assert payload["rows"][0]["learning_bucket"] == "missed_repricing"


def test_stale_models_downgrades_fast_warm_touch_exit(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "LEMD",
              "city": "Madrid",
              "side": "YES",
              "bucket_c": 32,
              "thermal_core_label": "fast_warm_breakout",
              "thermal_core_live_review_verdict": "touch_exit_review",
              "thermal_core_live_review_score": 70,
              "thermal_core_warm_rate_60m_c_h": 3.6,
              "fresh_yes_price": 0.07,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(input_json=input_json, models_stale=True)

    assert payload["summary"]["pass_touch_exit_corridor"] == 0
    assert payload["summary"]["blocked"] == 1
    assert "models_stale_fast_warm_shadow_only" in payload["rows"][0]["thermal_core_corridor_blockers"]


def test_yes_ladder_hot_passes_shadow_corridor_only(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    input_json.write_text(
        """
        {
          "rows": [
            {
              "icao": "KATL",
              "city": "Atlanta",
              "side": "YES",
              "bucket_c": 84,
              "actual_market_bucket": 84,
              "current_market_bucket": 84,
              "thermal_core_label": "yes_ladder_hot",
              "thermal_core_review_eligible": true,
              "thermal_core_live_review_verdict": "yes_ladder_hot_review",
              "thermal_core_live_review_score": 80,
              "fresh_yes_price": 0.24,
              "quote_status": "ok",
              "yes_token_id": "yes-token",
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=input_json,
        models_stale=False,
        generated_at_utc="2026-05-27T16:00:00+00:00",
    )

    assert payload["summary"]["pass_live_corridor"] == 0
    assert payload["summary"]["pass_shadow_corridor"] == 1
    assert payload["rows"][0]["thermal_core_corridor_permission"] == "shadow_yes_ladder_hot"
    assert payload["rows"][0]["scanner_live_eligible"] is False
    assert payload["rows"][0]["yes_ladder_exit_required"] is True


def test_corridor_writes_outputs(tmp_path: Path) -> None:
    input_json = tmp_path / "review.json"
    output_json = tmp_path / "corridor.json"
    output_md = tmp_path / "corridor.md"
    input_json.write_text('{"rows":[]}', encoding="utf-8")

    payload = run_thermal_core_live_corridor(input_json=input_json, output_json=output_json, output_md=output_md)

    assert payload["summary"]["rows"] == 0
    assert output_json.exists()
    assert "Thermal Core Live Corridor" in output_md.read_text(encoding="utf-8")
