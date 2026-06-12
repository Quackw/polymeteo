import sys
from pathlib import Path

from scripts import weather_brain_pre_flip_alert_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_pre_flip_alert_board_fixtures import brain_row, build, write_json

def test_pre_flip_board_bridges_low_core_probability_for_clean_directional_upper_no(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.6,
                "distance_to_next_bucket": 0.4,
                "required_rate_to_next_bucket": 0.3,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 82,
                "market_yes_price": 0.23,
                "market_no_price": 0.77,
                "core_probability": 0.24,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "F",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 86,
                "strategy_decision": "paper_rehearsal",
                "decision_reason": "upper bucket still looks overpriced before peak",
                "alignment_score": 10,
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "strategy_bucket_weather_supported": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is True
    assert row["review_alert_candidate"] is False
    assert "directional_upper_no_low_core_bridge:0.230:0.240" in row["strategy_core_reasons"]
    assert "core_probability_too_low" not in row["strategy_core_blockers"]


def test_pre_flip_board_bridges_low_core_probability_for_aligned_upper_no_runner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(primary_bucket=24, runner_up_buckets=[{"bucket": 25, "probability": 0.243735, "roles": ["next_threshold"], "support": ["heating_path_threshold"]}])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.6,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.27,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 25,
                "market_yes_price": 0.0315,
                "market_no_price": 0.9685,
                "core_probability": 0.243735,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 25,
                "alignment_score": 65,
                "weather_brain_gate": "weather_brain_runner_supported",
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is True
    assert "aligned_upper_no_low_core_bridge:0.032:0.244" in row["strategy_core_reasons"]
    assert "core_probability_too_low" not in row["strategy_core_blockers"]


def test_pre_flip_board_can_use_soft_upper_no_alignment_from_uncertain_runner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(primary_bucket=24, runner_up_buckets=[{"bucket": 25, "probability": 0.243735, "roles": ["neighbor_noise"]}])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.6,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.27,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 25,
                "market_yes_price": 0.0315,
                "market_no_price": 0.9685,
                "core_probability": 0.243735,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 25,
                "alignment_score": 40,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_bucket_weather_supported": False,
                "strategy_decision": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert row["telegram_candidate_class"] == "review_only"
    assert "upper_no_soft_gate:runner_visible_but_brain_uncertain" in row["strategy_core_reasons"]
    assert "aligned_upper_no_low_core_bridge:0.032:0.244" in row["strategy_core_reasons"]


def test_pre_flip_board_demotes_ultra_cheap_low_core_bridge_to_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(primary_bucket=24, runner_up_buckets=[{"bucket": 25, "probability": 0.243735, "roles": ["next_threshold"], "support": ["heating_path_threshold"]}])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.6,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.27,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 25,
                "market_yes_price": 0.004,
                "market_no_price": 0.996,
                "core_probability": 0.243735,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 25,
                "alignment_score": 65,
                "weather_brain_gate": "weather_brain_runner_supported",
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert row["telegram_candidate_class"] == "review_only"
    assert "aligned_upper_no_low_core_bridge:0.004:0.244" in row["strategy_core_reasons"]


def test_pre_flip_board_never_sends_legacy_strategy_to_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.2,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.27,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 82,
                "market_yes_price": 0.18,
                "market_no_price": 0.82,
                "core_probability": 0.47,
                "market_verdict": "strategy_watch",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "F",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 82,
                "alignment_score": 80,
                "weather_brain_gate": "weather_brain_primary_aligned",
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is False


def test_pre_flip_board_demotes_fragile_low_core_bridge_to_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(primary_bucket=24, runner_up_buckets=[{"bucket": 25, "probability": 0.243735, "roles": ["neighbor_noise"]}])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 3.4,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.27,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "cloud_signal": "cloud_unknown",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 25,
                "market_yes_price": 0.0315,
                "market_no_price": 0.9685,
                "core_probability": 0.243735,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 25,
                "alignment_score": 40,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_bucket_weather_supported": False,
                "strategy_decision": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert row["telegram_candidate_class"] == "review_only"
    assert "aligned_upper_no_low_core_bridge:0.032:0.244" in row["strategy_core_reasons"]


def test_pre_flip_board_keeps_directional_upper_no_review_only_when_core_too_thin(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.6,
                "distance_to_next_bucket": 0.4,
                "required_rate_to_next_bucket": 0.3,
                "warm_rate_30m_c_h": 1.0,
                "warm_rate_60m_c_h": 1.2,
            }
        ],
        weather=[
            {
                "icao": "KORD",
                "weather_trust_verdict": "supports_early_heating_path",
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "dry_air_heating_support",
                "wind_signal": "calm_heating_support",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 82,
                "market_yes_price": 0.23,
                "market_no_price": 0.77,
                "core_probability": 0.18,
                "market_verdict": "core_probability_too_low",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "F",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 86,
                "strategy_decision": "paper_rehearsal",
                "decision_reason": "upper bucket still looks overpriced before peak",
                "alignment_score": 10,
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "strategy_bucket_weather_supported": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_entry_window_watch"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert "core_probability_too_low" in row["strategy_core_blockers"]


def test_pre_flip_board_does_not_keep_low_core_bridge_review_when_weather_warns_and_precip_brakes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-12",
                primary_bucket=16,
                confidence=21,
                runner_up_buckets=[
                    {"bucket": 17, "probability": 0.268156, "roles": ["next_threshold"], "support": ["heating_path_threshold"]},
                ],
            )
        ],
        gap=[{"icao": "SBGR", "priority": "P2"}],
        heat=[
            {
                "icao": "SBGR",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 3.49,
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 0.286,
                "warm_rate_30m_c_h": 2.348,
                "warm_rate_60m_c_h": 2.28,
            }
        ],
        weather=[
            {
                "icao": "SBGR",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "precip_heating_block",
            }
        ],
        core_market=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-12",
                "bucket": 17,
                "market_yes_price": 0.005,
                "market_no_price": 0.995,
                "core_probability": 0.268156,
                "market_verdict": "core_market_edge_unconfirmed",
                "event_url": "https://polymarket.com/event/sbgr-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "SBGR",
                "weather_brain_icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 17,
                "alignment_score": 40,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_bucket_weather_supported": False,
                "strategy_decision": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_entry_window_watch"
    assert row["strategy_core_reasons"] == [
        "entry_window_strategy:pre_peak_stall_upper_NO",
        "entry_window_decision:watch_only",
    ]
    assert "core_market_not_confirming_strategy" in row["strategy_core_blockers"]
    assert row["weather_trust_verdict"] == "weather_warns_against_bucket_chase"
    assert row["weather_brake"] == "precip_brake"
    assert row["alert_status"] == "observe_only"
    assert row["signal_state"]["status"] == "cancelled"
    assert row["review_alert_candidate"] is False
    assert row["telegram_alert_candidate"] is False
    assert row["telegram_candidate_class"] == "not_candidate"
    assert "weather_not_supportive:weather_warns_against_bucket_chase" in row["signal_state"]["reasons"]
    assert "precip_brake" in row["signal_state"]["reasons"]
