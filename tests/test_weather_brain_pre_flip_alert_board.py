import sys
from pathlib import Path

from scripts import weather_brain_pre_flip_alert_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_pre_flip_alert_board_fixtures import brain_row, build, write_json

def test_pre_flip_board_keeps_weather_only_signal_out_of_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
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
        profile=[{"icao": "KORD", "head_bias": "watch_wind_shift_before_trusting_late_heating_extension"}],
        evidence=[{"icao": "KORD", "verdict": "pre_helicopter_watch"}],
    )

    row = payload["rows"][0]
    assert row["alert_status"] in {"pre_flip_watch", "pre_flip_strong"}
    assert row["candidate_next_bucket"] == 82
    assert row["candidate_bucket_source"] == "runner_next"
    assert row["candidate_bucket_link_status"] == "missing_strategy_bucket"
    assert row["market_comparison"]["candidate_market_yes_price"] == 0.42
    assert row["market_comparison"]["market_event_url"] == "https://polymarket.com/event/chicago-test"
    assert row["strategy_core_gate"] == "weather_only_watch"
    assert row["telegram_alert_candidate"] is False
    assert payload["summary"]["telegram_alert_candidates"] == 0


def test_pre_flip_board_blocks_pre_peak_runner_watch_from_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(brain_verdict="brain_pre_peak_runner_watch")],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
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
        evidence=[{"icao": "KORD", "verdict": "pre_helicopter_watch"}],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "observe_only"
    assert row["telegram_alert_candidate"] is False
    assert "brain_context:brain_pre_peak_runner_watch" in row["blockers"]


def test_pre_flip_board_keeps_ordinary_missing_runner_bucket_as_missing_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(runner_up_buckets=[])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "building",
                "temperature_phase": "morning_build",
                "distance_to_next_bucket": 2.4,
                "required_rate_to_next_bucket": 0.9,
                "warm_rate_30m_c_h": 0.1,
                "warm_rate_60m_c_h": 0.1,
            }
        ],
        weather=[{"icao": "KORD", "weather_trust_verdict": "weather_context_watch"}],
    )

    row = payload["rows"][0]
    assert row["candidate_next_bucket"] is None
    assert row["raw_candidate_next_bucket"] is None
    assert row["candidate_bucket_source"] == "missing_candidate"
    assert row["candidate_bucket_link_status"] == "missing_strategy_bucket"
    assert row["strategy_alignment_bucket"] is None


def test_bucket_linkage_uses_directional_strategy_bucket_when_runner_candidate_missing() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=27,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "strategy_entry_window_watch",
            "strategy_core_reasons": ["entry_window_strategy:pre_peak_stall_upper_NO"],
            "strategy_alignment": {
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 32,
            },
        },
    )

    assert detail == {
        "candidate_next_bucket": 32,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "directional_strategy_bucket",
        "candidate_bucket_link_status": "candidate_aligned",
        "strategy_alignment_bucket": 32,
    }


def test_bucket_linkage_finds_directional_strategy_row_when_gate_has_no_alignment() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=27,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "HKO",
                "local_date": "2026-06-10",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 32,
                "weather_brain_gate": "profile_supports_upper_no_caution",
                "strategy_decision": "review_only_city_quarantine",
                "alignment_score": 70,
            }
        ],
        local_date="2026-06-10",
    )

    assert detail == {
        "candidate_next_bucket": 32,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "directional_strategy_bucket",
        "candidate_bucket_link_status": "candidate_aligned",
        "strategy_alignment_bucket": 32,
    }


def test_bucket_linkage_primary_fallback_alignment_stays_diagnostic_only() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=18,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "EDDM",
                "local_date": "2026-06-09",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 18,
                "weather_brain_gate": "primary_visible_but_brain_uncertain",
                "strategy_decision": "blocked_by_late_price",
                "alignment_score": 45,
            }
        ],
        local_date="2026-06-09",
    )

    assert detail == {
        "candidate_next_bucket": None,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "missing_candidate",
        "candidate_bucket_link_status": "primary_fallback_aligned",
        "strategy_alignment_bucket": 18,
    }


def test_pre_flip_board_adds_linked_market_for_directional_strategy_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                primary_bucket=81,
                runner_up_buckets=[],
                brain_verdict="brain_uncertain",
            )
        ],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "stalling",
                "temperature_phase": "pre_peak",
                "distance_to_next_bucket": 2.4,
                "required_rate_to_next_bucket": 0.9,
                "warm_rate_30m_c_h": 0.1,
                "warm_rate_60m_c_h": 0.1,
            }
        ],
        weather=[{"icao": "KORD", "weather_trust_verdict": "weather_context_watch"}],
        strategy=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 82,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_decision": "lesson_only",
                "alignment_score": 40,
            }
        ],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 82,
                "target": "next",
                "market_yes_price": 0.22,
                "market_no_price": 0.78,
                "core_probability": 0.31,
                "market_verdict": "core_market_edge_watch",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["candidate_next_bucket"] == 82
    assert row["candidate_bucket_source"] == "directional_strategy_bucket"
    assert row["market_comparison"]["market_compare_status"] == "no_candidate_bucket"
    assert row["candidate_bucket_market_comparison"]["market_compare_status"] == "market_not_pricing_candidate_yet"
    assert row["candidate_bucket_market_comparison"]["candidate_market_yes_price"] == 0.22
    assert row["candidate_bucket_market_comparison"]["candidate_market_no_price"] == 0.78
    assert row["strategy_alignment_market_comparison"]["market_compare_status"] == "market_not_pricing_candidate_yet"
    assert row["strategy_alignment_market_comparison"]["candidate_market_yes_price"] == 0.22


def test_pre_flip_board_promotes_strategy_core_confirmed_next_threshold_to_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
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
        profile=[{"icao": "KORD", "head_bias": "watch_wind_shift_before_trusting_late_heating_extension"}],
        evidence=[{"icao": "KORD", "verdict": "pre_helicopter_watch"}],
        core_market=[
            {
                "icao": "KORD",
                "local_date": "2026-06-04",
                "bucket": 82,
                "market_yes_price": 0.42,
                "market_no_price": 0.58,
                "core_probability": 0.38,
                "market_verdict": "strategy_watch",
                "event_url": "https://polymarket.com/event/chicago-test",
                "market_unit": "F",
            }
        ],
        strategy=[
            {
                "icao": "KORD",
                "weather_brain_icao": "KORD",
                "strategy": "confirmed_bucket_lag",
                "side": "YES",
                "strategy_bucket": 82,
                "weather_brain_gate": "weather_brain_runner_supported",
                "alignment_score": 65,
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_core_gate"] == "strategy_core_ready"
    assert row["signal_state"]["status"] == "active"
    assert row["signal_state"]["reasons"] == ["model_strategy_core_agree"]
    assert row["entry_timing_state"] == "entry_window"
    assert row["telegram_alert_candidate"] is True
    assert payload["summary"]["telegram_alert_candidates"] == 1


def test_pre_flip_board_opens_entry_window_watch_without_exact_bucket_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 3.2,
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
                "market_yes_price": 0.24,
                "market_no_price": 0.76,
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
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": None,
                "decision": "blocked_by_source",
                "decision_score": 20,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["entry_timing_state"] == "entry_window"
    assert row["strategy_core_gate"] == "strategy_entry_window_watch"
    assert row["signal_state"]["status"] == "active"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert row["telegram_candidate_class"] == "review_only"
    assert payload["summary"]["telegram_alert_candidates"] == 0
    assert payload["summary"]["review_alert_candidates"] == 1


def test_pre_flip_board_opens_entry_window_watch_from_directional_upper_no_support(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.8,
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
                "market_yes_price": 0.24,
                "market_no_price": 0.76,
                "core_probability": 0.24,
                "market_verdict": "strategy_watch",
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
    assert row["review_alert_candidate"] is True
    assert row["telegram_alert_candidate"] is False
    assert row["candidate_next_bucket"] == 82
    assert row["candidate_bucket_source"] == "runner_next"
    assert row["candidate_bucket_link_status"] == "strategy_above_candidate"
    assert row["strategy_alignment_bucket"] == 86
    assert "entry_window_upper_no_above_runner:86" in row["strategy_core_reasons"]


def test_pre_flip_board_can_use_directional_upper_no_as_core_ready_when_market_core_supports_it(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.4,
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
                "market_yes_price": 0.27,
                "market_no_price": 0.73,
                "core_probability": 0.33,
                "market_verdict": "strategy_watch",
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
    assert row["candidate_next_bucket"] == 82
    assert row["candidate_bucket_source"] == "runner_next"
    assert row["candidate_bucket_link_status"] == "strategy_above_candidate"
    assert row["strategy_alignment_bucket"] == 86
    assert row["telegram_alert_candidate"] is True
    assert row["review_alert_candidate"] is False
    assert row["signal_state"]["status"] == "active"


def test_pre_flip_board_demotes_unconfirmed_core_market_edge_to_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row()],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "hours_to_peak": 2.4,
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
                "market_yes_price": 0.27,
                "market_no_price": 0.73,
                "core_probability": 0.33,
                "market_verdict": "core_market_edge_unconfirmed",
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
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is True
    assert row["telegram_candidate_class"] == "review_only"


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


