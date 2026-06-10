import json
from pathlib import Path

from scripts import weather_brain_pre_flip_alert_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, brain=None, gap=None, heat=None, weather=None, profile=None, evidence=None, strategy=None, core_market=None) -> dict:
    brain_p = tmp_path / "brain.json"
    gap_p = tmp_path / "gap.json"
    heat_p = tmp_path / "heat.json"
    weather_p = tmp_path / "weather.json"
    profile_p = tmp_path / "profile.json"
    pre_p = tmp_path / "pre.json"
    matrix_p = tmp_path / "matrix.json"
    watch_p = tmp_path / "watch.json"
    core_market_p = tmp_path / "core_market.json"
    strategy_p = tmp_path / "strategy.json"
    write_json(brain_p, {"rows": brain or []})
    write_json(gap_p, {"rows": gap or []})
    write_json(heat_p, {"rows": heat or []})
    write_json(weather_p, {"rows": weather or []})
    write_json(profile_p, {"rows": profile or []})
    write_json(pre_p, {"rows": evidence or []})
    write_json(matrix_p, {"rows": []})
    write_json(watch_p, {"rows": []})
    write_json(
        core_market_p,
        {
            "rows": core_market
            if core_market is not None
            else [
                {
                    "icao": "KORD",
                    "local_date": "2026-06-04",
                    "bucket": 82,
                    "target": "next",
                    "market_yes_price": 0.42,
                    "market_no_price": 0.58,
                    "core_probability": 0.27,
                    "market_verdict": "market_watching_candidate",
                    "event_url": "https://polymarket.com/event/chicago-test",
                    "market_unit": "F",
                    "quote_timestamp_utc": "2026-06-04T12:00:00+00:00",
                }
            ]
        },
    )
    write_json(strategy_p, {"rows": strategy or []})
    return board.build_payload(
        brain_json=brain_p,
        gap_json=gap_p,
        heating_json=heat_p,
        weather_json=weather_p,
        profile_json=profile_p,
        pre_helicopter_json=pre_p,
        helicopter_matrix_json=matrix_p,
        watch_evidence_json=watch_p,
        core_market_json=core_market_p,
        strategy_alignment_json=strategy_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "KORD",
        "city": "Chicago",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_uncertain",
        "primary_bucket": 81,
        "runner_up_buckets": [
            {"bucket": 82, "probability": 0.27, "roles": ["next_threshold"], "support": ["heating_path_threshold"]},
            {"bucket": 80, "probability": 0.14, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
        ],
        "confidence": 35,
    }
    row.update(overrides)
    return row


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
