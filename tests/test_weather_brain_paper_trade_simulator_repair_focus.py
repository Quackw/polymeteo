import sys
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim
from scripts.weather_brain_paper_trade_summary import summarize as summarize_paper_rows

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import alignment_row, build, preflip_row


def test_primary_aligned_missing_strategy_bucket_is_not_counted_as_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EGLC",
                city="London",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=19,
                strategy_price=None,
                weather_brain_gate="weather_brain_primary_aligned",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="EGLC",
                local_date="2026-06-14",
                primary_bucket=19,
                candidate_next_bucket=20,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["diagnostic_blocker_reason_group"] == "paper_observation_bucket_alignment"
    assert row["preflip_bucket_link_status"] == "missing_strategy_bucket"
    assert payload["summary"]["paper_money_lane_current_actionable_blocked_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_repair_focus_details"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_details"] == []


def test_strategy_contradicts_missing_strategy_bucket_is_not_counted_as_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLGA",
                city="NYC / LaGuardia",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="YES",
                strategy_bucket=68,
                strategy_price=0.115,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-14",
                primary_bucket=83,
                candidate_next_bucket=84,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                alert_status="pre_flip_watch",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert row["preflip_bucket_link_status"] == "missing_strategy_bucket"
    assert payload["summary"]["paper_money_lane_current_actionable_blocked_rows"] == 1
    assert payload["summary"]["paper_money_lane_current_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_repair_focus_details"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_details"] == []


def test_review_only_city_quarantine_is_not_counted_as_live_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EDDM",
                city="Munich",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_price=0.32,
                strategy_decision="review_only_city_quarantine",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="EDDM",
                local_date="2026-06-15",
                primary_bucket=22,
                candidate_next_bucket=23,
                candidate_bucket_source="runner_next",
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "review_only_city_quarantine"
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["diagnostic_blocker_reason_group"] == "paper_observation_bucket_alignment"
    assert row["preflip_bucket_link_status"] != "missing_strategy_bucket"
    assert payload["summary"]["paper_money_lane_current_actionable_blocked_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_repair_focus_details"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_details"] == []


def test_paper_rehearsal_bucket_mismatch_is_not_counted_as_live_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=25,
                strategy_price=None,
                strategy_decision="paper_rehearsal",
                strategy_reason="strategy is useful for training and closeout, not money",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                local_date="2026-06-15",
                primary_bucket=27,
                candidate_next_bucket=28,
                candidate_bucket_source="runner_next",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "paper_rehearsal"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert payload["summary"]["paper_money_lane_current_actionable_blocked_rows"] == 1
    assert payload["summary"]["paper_money_lane_current_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_repair_focus_details"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_details"] == []


def test_soft_lane_blocks_market_price_already_high_as_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LEMD",
                city="Madrid",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=34,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LEMD",
                city="Madrid",
                primary_bucket=33,
                candidate_next_bucket=34,
                strategy_alignment_bucket=34,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "weakened", "reasons": ["model_strategy_core_agree", "market_price_already_high"]},
                market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
        decision_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "brain_verdict": "brain_uncertain",
                "source_trust": "medium_weather_trust",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "weakened"
    assert row["entry_price_raw"] == 0.495
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_after_fact_market_moved"
    assert row["diagnostic_blocker_reason_group"] == "after_fact_market_already_moved"
    assert payload["summary"]["paper_soft_supported_rows"] == 0
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_details"] == []


def test_lesson_only_after_fact_is_not_counted_as_post_window_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="MMMX",
                city="Mexico City",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=23,
                strategy_price=None,
                strategy_decision="lesson_only",
                strategy_score=18,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="MMMX",
                local_date="2026-06-15",
                primary_bucket=22,
                candidate_next_bucket=23,
                strategy_alignment_bucket=23,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="pre_flip_watch",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "weakened", "reasons": ["market_price_already_high"]},
                market_comparison={
                    "candidate_market_yes_price": 0.006,
                    "candidate_market_no_price": 0.994,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.006,
                    "candidate_market_no_price": 0.994,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.006,
                    "candidate_market_no_price": 0.994,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "MMMX",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "blockers": [{"blocker": "fallback_probability_surface"}, {"blocker": "fragile_weather_context"}],
                "model_quality_only": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "lesson_only"
    assert row["diagnostic_blocker_reason_group"] == "after_fact_market_already_moved"
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_details"] == []


def test_lesson_only_source_replay_tail_is_kept_in_post_window_repair_focus() -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "RCSS",
                "city": "Taipei",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strategy_decision": "lesson_only",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "observed_source_split_replay_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["RCSS"]
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "RCSS",
            "local_date": "2026-06-17",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "observed_source_split_replay_after_window",
        }
    ]


def test_watch_only_after_fact_is_not_counted_as_post_window_repair_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTAC",
                city="Ankara",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                strategy_price=None,
                strategy_decision="watch_only",
                strategy_score=50,
                weather_brain_gate="weather_brain_runner_supported",
                brain_verdict="brain_weather_watch",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTAC",
                local_date="2026-06-15",
                primary_bucket=26,
                candidate_next_bucket=27,
                strategy_alignment_bucket=27,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "weakened", "reasons": ["market_price_already_high"]},
                market_comparison={
                    "candidate_market_yes_price": 0.0055,
                    "candidate_market_no_price": 0.9945,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.0055,
                    "candidate_market_no_price": 0.9945,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.0055,
                    "candidate_market_no_price": 0.9945,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "LTAC",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "blockers": [{"blocker": "fallback_probability_surface"}, {"blocker": "review_only_low_core_bridge"}],
                "model_quality_only": True,
                "preflip_model_quality_only": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "watch_only"
    assert row["diagnostic_blocker_reason_group"] == "after_fact_market_already_moved"
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_post_window_repair_focus_details"] == []
