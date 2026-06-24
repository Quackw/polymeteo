from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import alignment_row, build, preflip_row


def test_strategy_without_bucket_is_brain_not_price_even_in_entry_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=88,
                candidate_next_bucket=89,
                entry_timing_state="entry_window",
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                market_comparison={
                    "candidate_market_yes_price": 0.225,
                    "candidate_market_no_price": 0.775,
                    "candidate_core_probability": 0.243735,
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["diagnostic_blocker_subclass"] == "strategy_without_bucket"
    assert row["diagnostic_blocker_reason_group"] == "strategy_without_bucket"
    assert payload["summary"]["paper_rows_missing_strategy_bucket"] == 1
    assert payload["summary"]["paper_blocked_strategy_without_bucket_rows"] == 1
    assert payload["summary"]["paper_actionable_blocked_rows"] == 0
    assert payload["summary"]["by_actionable_blocker_class"] == {}


def test_summary_separates_strategy_without_bucket_from_actionable_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            ),
            alignment_row(
                icao="ZBAA",
                city="Beijing",
                local_date="2026-06-09",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=28,
                strategy_price=0.34,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                alignment_reason="source_repair_required",
                gap_priority="P1",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=88,
                candidate_next_bucket=89,
                entry_timing_state="entry_window",
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                market_comparison={
                    "candidate_market_yes_price": 0.225,
                    "candidate_market_no_price": 0.775,
                    "candidate_core_probability": 0.243735,
                },
            ),
            preflip_row(
                icao="ZBAA",
                local_date="2026-06-09",
                primary_bucket=28,
                candidate_next_bucket=28,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["late_context"]},
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["rows"] == 2
    assert summary["paper_rows_with_strategy_bucket"] == 1
    assert summary["paper_rows_missing_strategy_bucket"] == 1
    assert summary["paper_blocked_rows"] == 2
    assert summary["paper_blocked_strategy_without_bucket_rows"] == 1
    assert summary["paper_actionable_blocked_rows"] == 1
    assert summary["by_actionable_blocker_class"] == {"timing": 1}


def test_summary_separates_money_lane_actionable_blockers_from_research_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-04",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.25,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_late_context",
            ),
            alignment_row(
                icao="KAUS",
                city="Austin",
                local_date="2026-06-04",
                strategy="post_peak_upper_NO",
                side="NO",
                strategy_bucket=86,
                strategy_price=0.10,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_bucket_vision_repair",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                local_date="2026-06-04",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["late_context"]},
            ),
            preflip_row(
                icao="KAUS",
                local_date="2026-06-04",
                primary_bucket=77,
                candidate_next_bucket=78,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["weather_not_supportive:insufficient_weather_variables"]},
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["money_lane_strategies"] == ["confirmed_bucket_lag", "pre_peak_stall_upper_NO"]
    assert summary["paper_actionable_blocked_rows"] == 2
    assert summary["paper_money_lane_rows"] == 1
    assert summary["paper_money_lane_blocked_rows"] == 1
    assert summary["paper_money_lane_actionable_blocked_rows"] == 1
    assert summary["by_money_lane_strategy_actionable_blocker_class"] == {
        "pre_peak_stall_upper_NO": {"timing": 1}
    }
    assert summary["by_money_lane_strategy_actionable_reason_group"] == {
        "pre_peak_stall_upper_NO": {"late_context_core_blocked": 1}
    }
    assert summary["by_money_lane_strategy_preflip_bucket_link_status"] == {
        "pre_peak_stall_upper_NO": {"candidate_aligned": 1}
    }
    assert summary["by_money_lane_strategy_candidate_bucket_source"] == {
        "pre_peak_stall_upper_NO": {"candidate_next_bucket": 1}
    }
    assert summary["paper_research_rows"] == 1
    assert summary["paper_research_actionable_blocked_rows"] == 1


def test_summary_explains_when_alignment_has_no_money_lane_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-04",
                strategy="post_peak_upper_NO",
                side="NO",
                strategy_bucket=88,
                strategy_price=0.16,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_bucket_vision_repair",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-04",
                primary_bucket=82,
                candidate_next_bucket=83,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["weather_not_supportive:fragile_weather_context"]},
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["rows"] == 1
    assert summary["paper_money_lane_rows"] == 0
    assert summary["paper_money_lane_blocked_rows"] == 0
    assert summary["paper_money_lane_actionable_blocked_rows"] == 0
    assert summary["paper_money_lane_zero_reason"] == "no_money_lane_strategy_rows_in_alignment_output"
    assert summary["by_strategy_all_rows"] == {"post_peak_upper_NO": 1}
    assert summary["by_money_lane_strategy"] == {}
    assert summary["by_money_lane_strategy_actionable_blocker_class"] == {}
    assert summary["by_money_lane_strategy_actionable_reason_group"] == {}
    assert summary["by_money_lane_strategy_preflip_bucket_link_status"] == {}
    assert summary["by_money_lane_strategy_candidate_bucket_source"] == {}

    markdown = sim.render_markdown(payload)
    assert "Money-lane zero reason: `no_money_lane_strategy_rows_in_alignment_output`" in markdown
    assert "All strategy rows: `{'post_peak_upper_NO': 1}`" in markdown
    assert "Money-lane strategy rows: `{}`" in markdown
    assert "Money-lane strategy vs blocker classes: `{}`" in markdown
    assert "Money-lane strategy vs reason groups: `{}`" in markdown
    assert "Money-lane strategy vs preflip link status: `{}`" in markdown
    assert "Money-lane strategy vs candidate source: `{}`" in markdown
