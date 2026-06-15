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


def test_bucket_linkage_keeps_mismatched_strategy_alignment_bucket_with_runner_candidate() -> None:
    detail = board.bucket_linkage_detail(
        status="pre_flip_watch",
        primary_bucket=74,
        raw_candidate_bucket=75,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "KLAX",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 72,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_decision": "watch_only",
                "alignment_score": 40,
                "source_board": "strategy_decision_board",
            }
        ],
        local_date="2026-06-14",
    )

    assert detail == {
        "candidate_next_bucket": 75,
        "raw_candidate_next_bucket": 75,
        "candidate_bucket_source": "runner_next",
        "candidate_bucket_link_status": "primary_fallback_mismatch",
        "strategy_alignment_bucket": 72,
    }


def test_hydrate_strategy_alignment_keeps_runner_mismatch_diagnostic_only() -> None:
    hydrated = board.hydrate_strategy_alignment(
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_core_blockers": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
            "strategy_alignment": {},
        },
        inferred_alignment={
            "icao": "KLAX",
            "source_board": "strategy_decision_board",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 72,
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "alignment_score": 40,
            "alignment_reason": "bucket is runner-up but brain is uncertain/context-only",
        },
        bucket_linkage={
            "candidate_next_bucket": 75,
            "candidate_bucket_source": "runner_next",
            "candidate_bucket_link_status": "primary_fallback_mismatch",
            "strategy_alignment_bucket": 72,
        },
    )

    assert hydrated["strategy_alignment"] == {}
    assert hydrated["strategy_core_blockers"] == [
        "no_strategy_bucket_alignment",
        "core_market_not_confirming_strategy",
    ]


def test_pre_flip_board_hydrates_contradictory_upper_no_alignment_for_diagnostics(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="KSEA",
                city="Seattle",
                local_date="2026-06-12",
                primary_bucket=73,
                runner_up_buckets=[],
                brain_verdict="brain_uncertain",
            )
        ],
        gap=[{"icao": "KSEA", "priority": "P2"}],
        heat=[
            {
                "icao": "KSEA",
                "heating_path": "watching",
                "temperature_phase": "late_watch",
                "distance_to_next_bucket": 3.2,
                "required_rate_to_next_bucket": 1.3,
                "warm_rate_30m_c_h": 0.1,
                "warm_rate_60m_c_h": 0.2,
            }
        ],
        weather=[{"icao": "KSEA", "weather_trust_verdict": "weather_context_watch"}],
        strategy=[
            {
                "icao": "KSEA",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 68,
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "strategy_decision": "lesson_only",
                "alignment_score": 10,
                "strategy_score": 18,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["candidate_next_bucket"] is None
    assert row["candidate_bucket_source"] == "missing_candidate"
    assert row["candidate_bucket_link_status"] == "primary_fallback_mismatch"
    assert row["strategy_alignment_bucket"] == 68
    assert row["strategy_alignment"]["strategy"] == "pre_peak_stall_upper_NO"
    assert "no_strategy_bucket_alignment" not in row["strategy_core_blockers"]
    assert "core_market_not_confirming_strategy" not in row["strategy_core_blockers"]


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
    assert row["strategy_alignment"]["strategy"] == "pre_peak_stall_upper_NO"
    assert row["strategy_alignment"]["strategy_bucket"] == 82
    assert "no_strategy_bucket_alignment" not in row["strategy_core_blockers"]
    assert "core_market_not_confirming_strategy" not in row["strategy_core_blockers"]
    assert row["market_comparison"]["market_compare_status"] == "no_candidate_bucket"
    assert row["candidate_bucket_market_comparison"]["market_compare_status"] == "market_not_pricing_candidate_yet"
    assert row["candidate_bucket_market_comparison"]["candidate_market_yes_price"] == 0.22
    assert row["candidate_bucket_market_comparison"]["candidate_market_no_price"] == 0.78
    assert row["strategy_alignment_market_comparison"]["market_compare_status"] == "market_not_pricing_candidate_yet"
    assert row["strategy_alignment_market_comparison"]["candidate_market_yes_price"] == 0.22


def test_pre_flip_board_does_not_claim_market_rejection_without_candidate_market_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(runner_up_buckets=[])],
        gap=[{"icao": "KORD", "priority": "P2"}],
        heat=[
            {
                "icao": "KORD",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "distance_to_next_bucket": 0.7,
                "required_rate_to_next_bucket": 0.4,
                "warm_rate_30m_c_h": 1.1,
                "warm_rate_60m_c_h": 1.3,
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
        core_market=[],
    )

    row = payload["rows"][0]
    assert row["market_comparison"]["market_compare_status"] == "no_candidate_bucket"
    assert row["candidate_bucket_market_comparison"]["market_compare_status"] == "candidate_not_quoted"
    assert "core_market_not_confirming_strategy" not in row["strategy_core_blockers"]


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
    assert row["model_quality_only"] is True


def test_pre_flip_board_late_hold_bucket_hold_is_not_marked_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=22,
                primary_bucket_role={
                    "bucket": 22,
                    "probability": 0.643612,
                    "roles": ["current_trace", "observed_day_max", "forecast_target"],
                    "support": ["temperature_trace", "model_tmax"],
                },
                runner_up_buckets=[
                    {"bucket": 20, "probability": 0.214537, "roles": ["weather_runner"]},
                    {"bucket": 21, "probability": 0.12, "roles": ["neighbor_noise"]},
                    {"bucket": 23, "probability": 0.11, "roles": ["next_threshold"]},
                ],
                best_probability=0.643612,
                surface_runner_gap=0.429,
                core_confidence="core_bucket_hold_watch",
            )
        ],
        gap=[{"icao": "SBGR", "priority": "P2"}],
        heat=[
            {
                "icao": "SBGR",
                "heating_path": "peak_locked",
                "temperature_phase": "near_peak",
                "distance_to_next_bucket": 1.0,
                "required_rate_to_next_bucket": 4.0,
                "warm_rate_30m_c_h": 3.129,
                "warm_rate_60m_c_h": 2.415,
            }
        ],
        weather=[
            {
                "icao": "SBGR",
                "weather_trust_verdict": "late_weather_context_only",
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "no_precip_signal",
            }
        ],
        core_market=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "bucket": 22,
                "market_yes_price": 0.28,
                "market_no_price": 0.72,
                "core_probability": 0.643612,
                "market_verdict": "core_market_edge_unconfirmed",
                "event_url": "https://polymarket.com/event/sao-paulo-test",
                "market_unit": "C",
            }
        ],
        strategy=[
            {
                "icao": "SBGR",
                "weather_brain_icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 23,
                "strategy_decision": "paper_rehearsal",
                "decision_reason": "upper bucket still looks overpriced near peak",
                "alignment_score": 65,
                "weather_brain_gate": "weather_brain_runner_supported",
                "strategy_bucket_weather_supported": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alert_status"] == "bucket_hold_strong"
    assert row["entry_timing_state"] == "late_hold"
    assert row["telegram_alert_candidate"] is False
    assert row["review_alert_candidate"] is False
    assert row["telegram_candidate_class"] == "not_candidate"
    assert row["model_quality_only"] is False
