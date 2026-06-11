import sys
from pathlib import Path

from scripts import weather_brain_pre_flip_alert_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_pre_flip_alert_board_fixtures import brain_row, build, write_json

def test_pre_flip_board_marks_bucket_hold_as_late_hold_not_fresh_entry(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-05",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=20,
                primary_bucket_role={
                    "bucket": 20,
                    "probability": 0.58,
                    "roles": ["current_trace", "observed_day_max", "forecast_target"],
                    "support": ["temperature_trace", "model_tmax"],
                },
                runner_up_buckets=[
                    {"bucket": 19, "probability": 0.20, "roles": ["neighbor_noise"]},
                    {"bucket": 21, "probability": 0.18, "roles": ["next_threshold"]},
                ],
                best_probability=0.58,
                surface_runner_gap=0.38,
            )
        ],
        gap=[{"icao": "RJTT", "priority": "P2"}],
        heat=[{"icao": "RJTT", "heating_path": "peak_locked", "temperature_phase": "past_peak"}],
        weather=[{"icao": "RJTT", "weather_trust_verdict": "late_weather_context_only"}],
        core_market=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "bucket": 20,
                "market_yes_price": 0.31,
                "market_no_price": 0.69,
                "core_probability": 0.58,
                "market_verdict": "strategy_watch",
                "event_url": "https://polymarket.com/event/tokyo-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "RJTT",
                "weather_brain_icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 20,
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "alignment_score": 82,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "bucket_hold_strong"
    assert row["candidate_next_bucket"] == 20
    assert row["candidate_bucket_source"] == "bucket_hold_primary"
    assert row["candidate_bucket_link_status"] == "candidate_aligned"
    assert row["strategy_alignment_bucket"] == 20
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["signal_state"]["status"] == "active"
    assert row["entry_timing_state"] == "late_hold"
    assert row["telegram_alert_candidate"] is False
    assert payload["summary"]["bucket_hold_telegram_candidates"] == 0


def test_pre_flip_board_marks_late_context_observe_only_row_as_late_hold_timing(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-05",
                brain_verdict="brain_late_context",
                primary_bucket=84,
                primary_bucket_role={
                    "bucket": 84,
                    "probability": 0.62,
                    "roles": ["current_trace", "observed_day_max"],
                    "support": ["temperature_trace"],
                },
                best_probability=0.62,
                surface_runner_gap=0.41,
                core_confidence="core_blocked_late",
            )
        ],
        gap=[{"icao": "KATL", "priority": "P2"}],
        heat=[
            {
                "icao": "KATL",
                "heating_path": "peak_locked",
                "temperature_phase": "afternoon_build",
                "hours_to_peak": 1.6,
            }
        ],
        weather=[{"icao": "KATL", "weather_trust_verdict": "late_weather_context_only"}],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "observe_only"
    assert row["entry_timing_state"] == "late_hold"
    assert row["telegram_alert_candidate"] is False


def test_pre_flip_board_keeps_pre_peak_bucket_hold_out_of_active_entry_status(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-06",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=84,
                primary_bucket_role={
                    "bucket": 84,
                    "probability": 0.61,
                    "roles": ["current_trace", "observed_day_max", "forecast_target"],
                    "support": ["temperature_trace", "model_tmax"],
                },
                runner_up_buckets=[
                    {"bucket": 83, "probability": 0.19, "roles": ["neighbor_noise"]},
                    {"bucket": 85, "probability": 0.14, "roles": ["next_threshold"]},
                ],
                best_probability=0.61,
                surface_runner_gap=0.42,
            )
        ],
        gap=[{"icao": "KMIA", "priority": "P2"}],
        heat=[
            {
                "icao": "KMIA",
                "heating_path": "building",
                "temperature_phase": "pre_peak",
                "hours_to_peak": 1.0,
            }
        ],
        weather=[{"icao": "KMIA", "weather_trust_verdict": "supports_early_heating_path"}],
        core_market=[
            {
                "icao": "KMIA",
                "local_date": "2026-06-06",
                "bucket": 84,
                "market_yes_price": 0.21,
                "market_no_price": 0.79,
                "core_probability": 0.61,
                "market_verdict": "strategy_watch",
                "event_url": "https://polymarket.com/event/miami-test",
                "market_unit": "F",
            }
        ],
        strategy=[
            {
                "icao": "KMIA",
                "weather_brain_icao": "KMIA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 84,
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "alignment_score": 88,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "bucket_hold_waiting_near_peak"
    assert row["entry_timing_state"] == "waiting_near_peak_confirmation"
    assert row["signal_state"]["status"] == "cancelled"
    assert row["near_peak_confirmation_state"] == "waiting_near_peak_confirmation"
    assert "temp_near_max" in row["near_peak_confirmation_missing"]
    assert "no_clear_weather_upside" in row["near_peak_confirmation_missing"]
    assert "bucket_hold_too_early_before_peak:1.00h" in row["blockers"]
    assert row["telegram_alert_candidate"] is False
    assert payload["summary"]["bucket_hold_telegram_candidates"] == 0
    assert payload["summary"]["bucket_hold_waiting_near_peak_icaos"] == ["KMIA"]


def test_pre_flip_board_blocks_bucket_hold_after_market_already_lifted(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="WMKK",
                city="Kuala Lumpur",
                local_date="2026-06-05",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=32,
                primary_bucket_role={
                    "bucket": 32,
                    "probability": 0.58,
                    "roles": ["observed_day_max"],
                    "support": ["temperature_trace"],
                },
                best_probability=0.58,
                surface_runner_gap=0.39,
            )
        ],
        gap=[{"icao": "WMKK", "priority": "P2"}],
        heat=[{"icao": "WMKK", "heating_path": "peak_locked", "temperature_phase": "past_peak"}],
        weather=[{"icao": "WMKK", "weather_trust_verdict": "late_weather_context_only"}],
        core_market=[
            {
                "icao": "WMKK",
                "local_date": "2026-06-05",
                "bucket": 32,
                "market_yes_price": 0.544,
                "market_no_price": 0.456,
                "core_probability": 0.586,
                "market_verdict": "core_market_fair",
                "recent_lift_move": 0.5175,
                "recent_price_path": [0.227, 0.243, 0.357, 0.335, 0.6865, 0.544],
                "event_url": "https://polymarket.com/event/kuala-lumpur-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "WMKK",
                "weather_brain_icao": "WMKK",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 32,
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "alignment_score": 82,
                "strategy_bucket_weather_supported": True,
                "strategy_blockers": ["price_too_high:0.544>0.35"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "bucket_hold_strong"
    assert row["strategy_core_gate"] == "weather_only_watch"
    assert row["signal_state"]["status"] == "cancelled"
    assert "market_already_moved" in row["signal_state"]["reasons"]
    assert row["telegram_alert_candidate"] is False
    assert "bucket_hold_after_fact_market_already_moved" in row["strategy_core_blockers"]
    assert payload["summary"]["bucket_hold_rows"] == 1
    assert payload["summary"]["bucket_hold_telegram_candidates"] == 0
    assert payload["summary"]["bucket_hold_after_fact_blocked"] == 1
    assert payload["summary"]["by_strategy_core_blocker"]["bucket_hold_after_fact_market_already_moved"] == 1
    assert payload["summary"]["after_fact_blocked_examples"] == [
        {
            "icao": "WMKK",
            "status": "bucket_hold_strong",
            "bucket": 32,
            "market_yes": 0.544,
            "recent_lift": 0.5175,
        }
    ]


def test_pre_flip_board_blocks_any_signal_when_market_already_prices_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="WSSS",
                city="Singapore",
                local_date="2026-06-05",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=33,
                primary_bucket_role={
                    "bucket": 33,
                    "probability": 0.58,
                    "roles": ["current_trace", "observed_day_max"],
                    "support": ["temperature_trace"],
                },
                best_probability=0.58,
                surface_runner_gap=0.35,
            )
        ],
        gap=[{"icao": "WSSS", "priority": "P2"}],
        heat=[{"icao": "WSSS", "heating_path": "peak_locked", "temperature_phase": "past_peak"}],
        weather=[{"icao": "WSSS", "weather_trust_verdict": "late_weather_context_only"}],
        core_market=[
            {
                "icao": "WSSS",
                "local_date": "2026-06-05",
                "bucket": 33,
                "market_yes_price": 0.9855,
                "market_no_price": 0.0145,
                "core_probability": 0.585,
                "market_verdict": "after_fact_price",
                "recent_lift_move": 0.3655,
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "WSSS",
                "weather_brain_icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 33,
                "weather_brain_gate": "weather_brain_primary_aligned",
                "alignment_score": 82,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["signal_state"]["status"] == "cancelled"
    assert row["signal_state"]["reasons"] == ["market_already_moved"]
    assert row["telegram_alert_candidate"] is False


def test_pre_flip_board_blocks_bucket_hold_when_still_before_peak(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="LTAC",
                city="Ankara",
                local_date="2026-06-05",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=25,
                primary_bucket_role={
                    "bucket": 25,
                    "probability": 0.58,
                    "roles": ["current_trace", "observed_day_max"],
                    "support": ["temperature_trace"],
                },
                best_probability=0.58,
                surface_runner_gap=0.39,
            )
        ],
        gap=[{"icao": "LTAC", "priority": "P2"}],
        heat=[
            {
                "icao": "LTAC",
                "heating_path": "peak_locked",
                "temperature_phase": "morning_build",
                "hours_to_peak": 1.87,
            }
        ],
        weather=[{"icao": "LTAC", "weather_trust_verdict": "late_weather_context_only"}],
        core_market=[
            {
                "icao": "LTAC",
                "local_date": "2026-06-05",
                "bucket": 25,
                "market_yes_price": 0.09,
                "market_no_price": 0.91,
                "core_probability": 0.586,
                "market_verdict": "core_market_edge_strong_watch",
                "recent_lift_move": 0.045,
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "LTAC",
                "weather_brain_icao": "LTAC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 25,
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "alignment_score": 82,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "bucket_hold_waiting_near_peak"
    assert row["entry_timing_state"] == "waiting_near_peak_confirmation"
    assert row["signal_state"]["status"] == "cancelled"
    assert row["near_peak_confirmation_state"] == "waiting_near_peak_confirmation"
    assert "no_clear_weather_upside" in row["near_peak_confirmation_missing"]
    assert row["telegram_alert_candidate"] is False
    assert "bucket_hold_too_early_before_peak:1.87h" in row["blockers"]


def test_pre_flip_board_blocks_bucket_hold_when_core_is_late_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="UUWW",
                city="Moscow",
                local_date="2026-06-05",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=24,
                primary_bucket_role={
                    "bucket": 24,
                    "probability": 0.54,
                    "roles": ["current_trace", "observed_day_max"],
                    "support": ["temperature_trace"],
                },
                best_probability=0.54,
                surface_runner_gap=0.32,
                core_confidence="core_blocked_late",
            )
        ],
        gap=[{"icao": "UUWW", "priority": "P2"}],
        heat=[
            {
                "icao": "UUWW",
                "heating_path": "peak_locked",
                "temperature_phase": "afternoon_build",
                "hours_to_peak": 1.02,
            }
        ],
        weather=[{"icao": "UUWW", "weather_trust_verdict": "late_weather_context_only"}],
        core_market=[
            {
                "icao": "UUWW",
                "local_date": "2026-06-05",
                "bucket": 24,
                "market_yes_price": 0.445,
                "market_no_price": 0.555,
                "core_probability": 0.54,
                "market_verdict": "strategy_watch",
                "recent_lift_move": 0.02,
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "UUWW",
                "weather_brain_icao": "UUWW",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 24,
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "alignment_score": 82,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "observe_only"
    assert row["signal_state"]["status"] == "cancelled"
    assert row["telegram_alert_candidate"] is False
    assert "core_not_bucket_hold_ready:core_blocked_late" in row["blockers"]


def test_pre_flip_board_blocks_humid_precip_brake(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(icao="KHOU", primary_bucket=81)],
        gap=[{"icao": "KHOU", "priority": "P2"}],
        heat=[
            {
                "icao": "KHOU",
                "heating_path": "accelerating",
                "distance_to_next_bucket": 0.4,
                "required_rate_to_next_bucket": 0.3,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KHOU",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "precip_signal": "precip_heating_block",
            }
        ],
        profile=[{"icao": "KHOU", "head_bias": "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout", "moisture_profile": "humid"}],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "observe_only"
    assert row["telegram_alert_candidate"] is False
    assert "precip_brake" in row["blockers"]


def test_pre_flip_board_does_not_alert_late_context_even_with_next_runner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(brain_verdict="brain_late_context")],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "peak_locked",
                "distance_to_next_bucket": 0.4,
                "required_rate_to_next_bucket": 0.3,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[{"icao": "KORD", "weather_trust_verdict": "late_weather_context_only"}],
        profile=[{"icao": "KORD", "head_bias": "watch_wind_shift_before_trusting_late_heating_extension"}],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "observe_only"
    assert row["telegram_alert_candidate"] is False
