from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from scripts.weather_market_inertia_daytime_runner import (
    FAST_QUOTE_MODE_EXPENSIVE_PROBE_LIMIT,
    FAST_QUOTE_MODE_MAX_TARGETS,
    FAST_QUOTE_MODE_RAW_WATCH_REPLAY_LIMIT,
    FULL_MODE_EXPENSIVE_PROBE_LIMIT,
    FULL_MODE_MAX_TARGETS,
    FULL_MODE_RAW_WATCH_REPLAY_LIMIT,
    board_runners_for_mode,
    build_payload,
    render_markdown,
    run_weather_market_inertia_fast_quote_radar_with_expensive_probes,
    run_weather_market_inertia_fast_quote_radar_full_serialized,
    run_weather_market_inertia_daytime_runner,
)


def runner(payload: Mapping[str, Any], calls: list[str], name: str):
    def _run() -> Mapping[str, Any]:
        calls.append(name)
        return payload

    return _run


def test_daytime_runner_executes_boards_in_order() -> None:
    calls: list[str] = []
    payload = build_payload(
        board_runners=[
            ("candidate", runner({"mode": "candidate", "read_only": True, "paper_only": True, "summary": {"rows": 2}}, calls, "candidate")),
            ("blocker_drilldown", runner({"mode": "drilldown", "read_only": True, "paper_only": True, "summary": {}}, calls, "blocker_drilldown")),
            ("early_watch", runner({"mode": "early", "read_only": True, "paper_only": True, "summary": {"watch_rows": 1}}, calls, "early_watch")),
            ("raw_watch_closeout", runner({"mode": "raw_closeout", "read_only": True, "paper_only": True, "summary": {"rows": 1, "closed_rows": 0, "pending_truth_rows": 1}}, calls, "raw_watch_closeout")),
            ("realistic_fill", runner({"mode": "fill", "read_only": True, "paper_only": True, "summary": {"rows": 1, "proven_direction_and_fill_rows": 1, "fill_plausible_wait_truth_rows": 0, "direction_win_fill_unproven_rows": 0, "by_evidence_status": {"proven_direction_and_fill": 1}, "unproven_win_repair_lanes": {}}}, calls, "realistic_fill")),
            ("capture_timing", runner({"mode": "timing", "read_only": True, "paper_only": True, "summary": {"rows": 1, "early_visible_rows": 1, "late_or_after_fact_rows": 0, "loop_trigger_runs": 3, "loop_skipped_high_load": 1, "trigger_status_done": 2, "trigger_status_lock_busy_skip": 1, "trigger_status_failed": 0, "latest_session_trigger_runs": 2, "latest_session_skipped_high_load": 0, "latest_session_interval_seconds": 180, "latest_session_max_load_1m": 2.75, "next_action": "keep watching"}}, calls, "capture_timing")),
            ("execution_readiness", runner({"mode": "execution", "read_only": True, "paper_only": True, "summary": {"not_execution_ready_rows": 1, "top_execution_blockers": {"missing_no_token_id": 1}}}, calls, "execution_readiness")),
            ("early_capture_gap", runner({"mode": "gap", "read_only": True, "paper_only": True, "summary": {}}, calls, "early_capture_gap")),
            ("evening_summary", runner({"mode": "summary", "read_only": True, "paper_only": True, "summary": {"verdict": "watch_fresh_candidates"}}, calls, "evening_summary")),
        ],
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert calls == ["candidate", "blocker_drilldown", "early_watch", "raw_watch_closeout", "realistic_fill", "capture_timing", "execution_readiness", "early_capture_gap", "evening_summary"]
    assert payload["summary"]["verdict"] == "early_watch_visible"
    assert payload["summary"]["early_watch_rows"] == 1
    assert payload["summary"]["raw_watch_closeout_rows"] == 1
    assert payload["summary"]["raw_watch_pending_truth_rows"] == 1
    assert payload["summary"]["realistic_fill_proven_rows"] == 1
    assert payload["summary"]["realistic_fill_unproven_win_repair_lanes"] == {}
    assert payload["summary"]["capture_timing_early_visible_rows"] == 1
    assert payload["summary"]["capture_timing_loop_trigger_runs"] == 3
    assert payload["summary"]["capture_timing_trigger_status_done"] == 2
    assert payload["summary"]["capture_timing_trigger_status_lock_busy_skip"] == 1
    assert payload["summary"]["capture_timing_trigger_status_failed"] == 0
    assert payload["summary"]["capture_timing_latest_session_trigger_runs"] == 2
    assert payload["summary"]["capture_timing_latest_session_skipped_high_load"] == 0
    assert payload["summary"]["execution_not_ready_rows"] == 1
    assert payload["policy"]["scheduling_changed_by_this_runner"] is False


def test_daytime_runner_marks_earlier_capture_needed_when_watch_is_empty() -> None:
    payload = build_payload(
        board_runners=[
            ("candidate", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 46, "blocked_would_win_rows": 23}}),
            ("early_watch", lambda: {"read_only": True, "paper_only": True, "summary": {"watch_rows": 0}}),
            ("early_capture_gap", lambda: {"read_only": True, "paper_only": True, "summary": {"priority_fix": "capture_quotes_before_after_fact_move"}}),
            ("evening_summary", lambda: {"read_only": True, "paper_only": True, "summary": {"verdict": "improve_early_capture"}}),
        ],
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "needs_earlier_intraday_capture"
    assert payload["summary"]["candidate_rows"] == 46
    assert payload["summary"]["early_watch_rows"] == 0


def test_daytime_runner_surfaces_raw_after_fact_watch() -> None:
    payload = build_payload(
        board_runners=[
            ("quote_capture", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 1, "blocked_after_fact_rows": 1}}),
            ("expensive_seed", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 2, "by_likely_cause": {"arrived_late_or_after_reprice": 2}, "by_timing_group": {"late_hold": 2}}}),
            ("late_reprice", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 1, "by_capture_lane": {"pre_after_fact_capture": 1}, "by_timezone_group": {"US_EAST": 1}}}),
            ("early_focus", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 1, "primary_focus_rows": 1, "primary_focus_groups": ["US_CENTRAL"], "focus_groups": ["US_CENTRAL"], "group_watch_plan": [{"timezone_group": "US_CENTRAL", "top_icaos": ["KDAL"], "recommended_kyiv_watch_window": "16:00-22:00 Kyiv"}], "next_action": "watch earlier"}}),
            ("candidate", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 52, "blocked_would_win_rows": 31}}),
            ("early_watch", lambda: {"read_only": True, "paper_only": True, "summary": {"watch_rows": 0, "raw_after_fact_watch_rows": 1, "pre_cancelled_reprice_focus_rows": 2, "pre_cancelled_reprice_focus_by_timing": {"watch_only": 2}, "pre_cancelled_reprice_focus_by_signal_status": {"cancelled": 2}, "pre_cancelled_reprice_focus_examples": [{"icao": "LEMD", "entry_no_price": 0.4}], "pre_cancelled_reprice_focus_window_plan": [{"timezone_group": "EURO_LAG", "recommended_kyiv_watch_window": "10:00-16:00 Kyiv", "top_icaos": ["LEMD"], "rows": 2}], "total_watch_rows": 1, "total_output_rows": 3}}),
            ("raw_watch_closeout", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 1, "closed_rows": 0, "pending_truth_rows": 1, "wins": 0, "losses": 0, "paper_pnl_usd": 0}}),
            ("cheap_after_cancel", lambda: {"read_only": True, "paper_only": True, "summary": {"cheap_after_cancel_rows": 2, "by_pattern": {"cheap_after_already_cancelled_sequence": 2}, "top_icaos": ["WSSS"], "examples": [{"icao": "WSSS", "first_cheap_price": 0.019}], "next_action": "use cheap-after-cancel rows to repair timing/signal logic before any promotion"}}),
            ("realistic_fill", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 2, "proven_direction_and_fill_rows": 1, "fill_plausible_wait_truth_rows": 0, "direction_win_fill_unproven_rows": 1, "by_evidence_status": {"direction_win_fill_unproven": 1, "proven_direction_and_fill": 1}, "unproven_win_repair_lanes": {"capture_full_book_snapshot": 1}, "historical_no_book_unrecoverable_rows": 13, "historical_no_depth_unrecoverable_rows": 4, "historical_repriced_unrecoverable_rows": 3, "historical_thin_depth_unrecoverable_rows": 1, "active_capture_full_book_rows": 0, "active_capture_no_depth_rows": 0, "active_capture_before_reprice_rows": 0, "active_thin_depth_rows": 0}}),
            ("capture_timing", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 1, "early_visible_rows": 0, "late_or_after_fact_rows": 1, "signal_state_blocked_rows": 2, "loop_trigger_runs": 4, "loop_skipped_high_load": 0, "latest_session_trigger_runs": 4, "latest_session_skipped_high_load": 0, "latest_session_interval_seconds": 180, "latest_session_max_load_1m": 2.75, "latest_trigger_started_at_utc": "2026-07-04T00:57:53+00:00", "latest_trigger_done_at_utc": "2026-07-04T00:54:52+00:00", "latest_trigger_duration_seconds": None, "latest_trigger_in_progress": True, "latest_completed_trigger_started_at_utc": "2026-07-04T00:53:42+00:00", "latest_completed_trigger_done_at_utc": "2026-07-04T00:54:52+00:00", "latest_completed_trigger_duration_seconds": 70.0, "next_action": "shift earlier"}}),
            ("preopen_readiness", lambda: {"read_only": True, "paper_only": True, "summary": {"profile": "asian_preopen", "timezone_group": "ASIAN_MORNING", "launch_guard_status": "too_early_wait", "real_run_allowed_now": False, "dry_run_allowed_now": True, "recommended_start_at_kyiv": "2026-07-05T01:45:00+03:00", "target_window_start_at_kyiv": "2026-07-05T02:00:00+03:00", "target_window_end_at_kyiv": "2026-07-05T08:00:00+03:00", "minutes_until_recommended_start": 971.5, "focus_rows": 5, "focus_top_icaos": ["WSSS", "WMKK", "ZSPD"], "focus_min_live_no_price": 0.79, "next_action": "wait for readiness window"}}),
            ("execution_readiness", lambda: {"read_only": True, "paper_only": True, "summary": {"not_execution_ready_rows": 1, "execution_evidence_present_rows": 0, "historical_book_snapshot_unrecoverable_rows": 13, "historical_orderbook_depth_unrecoverable_rows": 4, "historical_live_no_ask_worse_than_entry_rows": 3, "historical_thin_orderbook_depth_unrecoverable_rows": 1, "historical_after_fact_timing_not_live_eligible_rows": 21, "historical_cancelled_signal_not_live_eligible_rows": 21, "active_missing_full_book_rows": 0, "active_missing_no_depth_rows": 1, "active_live_no_ask_worse_than_entry_rows": 2, "active_thin_no_depth_rows": 0, "active_after_fact_timing_not_live_eligible_rows": 2, "active_cancelled_signal_not_live_eligible_rows": 2, "active_execution_blocker_rows": 2, "historical_only_not_ready_rows": 21, "active_execution_repair_queue": [{"blocker": "live_no_ask_worse_than_paper_entry", "rows": 2, "repair": "wait for a cheaper NO ask or reject the row"}], "active_execution_repair_examples": [{"icao": "RKPK", "entry_no_price": 0.0055, "best_no_ask": 0.9995}], "top_execution_blockers": {"historical_after_fact_timing_not_live_eligible": 1}}}),
            ("deal_passport", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 3, "main_assessment_ready_rows": 1, "research_only_rows": 2, "complete_entry_passport_rows": 2, "incomplete_entry_passport_rows": 1, "top_research_only_reasons": {"signal_cancelled_or_not_active": 2}, "top_missing_entry_fields": {"no_pool_size": 1}}}),
            ("bucket_hold_passport", lambda: {"read_only": True, "paper_only": True, "summary": {"target_strategy_alignment_rows": 4, "passport_rows": 2, "complete_entry_passport_rows": 1, "main_assessment_ready_rows": 0, "trusted_bucket_hold_paper_pnl_usd": 0, "rows_to_10_complete_entry": 9, "rows_to_20_complete_entry": 19, "rows_to_10_main_ready": 10, "rows_to_20_main_ready": 20, "top_missing_entry_fields": {"no_pool_size": 1}}}),
            ("cancelled_signal_audit", lambda: {"read_only": True, "paper_only": True, "summary": {"rows": 2, "book_rows": 2, "depth_rows": 2, "cheap_or_book_after_cancel_rows": 2, "by_reason": {"repriced_after_cancel": 2}, "window_plan": [{"timezone_group": "EURO_LAG", "top_icaos": ["LEMD"], "rows": 2}]}}),
            ("early_capture_gap", lambda: {"read_only": True, "paper_only": True, "summary": {"priority_fix": "capture_quotes_before_after_fact_move"}}),
            ("evening_summary", lambda: {"read_only": True, "paper_only": True, "summary": {"verdict": "watch_raw_after_fact_quotes"}}),
        ],
        generated_at_utc="2026-06-26T07:03:12+00:00",
    )

    assert payload["summary"]["verdict"] == "raw_after_fact_watch_visible"
    assert payload["summary"]["raw_after_fact_watch_rows"] == 1
    assert payload["summary"]["pre_cancelled_reprice_focus_rows"] == 2
    assert payload["summary"]["pre_cancelled_reprice_focus_by_timing"] == {"watch_only": 2}
    assert payload["summary"]["pre_cancelled_reprice_focus_examples"][0]["icao"] == "LEMD"
    assert payload["summary"]["pre_cancelled_reprice_focus_window_plan"] == [
        {
            "timezone_group": "EURO_LAG",
            "recommended_kyiv_watch_window": "10:00-16:00 Kyiv",
            "top_icaos": ["LEMD"],
            "rows": 2,
        }
    ]
    assert payload["summary"]["total_watch_rows"] == 1
    assert payload["summary"]["early_watch_total_output_rows"] == 3
    assert payload["summary"]["raw_watch_closeout_rows"] == 1
    assert payload["summary"]["raw_watch_pending_truth_rows"] == 1
    assert payload["summary"]["cheap_after_cancel_rows"] == 2
    assert payload["summary"]["cheap_after_cancel_by_pattern"] == {"cheap_after_already_cancelled_sequence": 2}
    assert payload["summary"]["cheap_after_cancel_top_icaos"] == ["WSSS"]
    assert payload["summary"]["cheap_after_cancel_examples"][0]["icao"] == "WSSS"
    assert payload["summary"]["realistic_fill_proven_rows"] == 1
    assert payload["summary"]["realistic_fill_unproven_win_rows"] == 1
    assert payload["summary"]["realistic_fill_unproven_win_repair_lanes"] == {"capture_full_book_snapshot": 1}
    assert payload["summary"]["realistic_fill_historical_no_book_unrecoverable_rows"] == 13
    assert payload["summary"]["realistic_fill_historical_no_depth_unrecoverable_rows"] == 4
    assert payload["summary"]["realistic_fill_historical_repriced_unrecoverable_rows"] == 3
    assert payload["summary"]["realistic_fill_historical_thin_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["realistic_fill_active_capture_full_book_rows"] == 0
    assert payload["summary"]["realistic_fill_active_capture_no_depth_rows"] == 0
    assert payload["summary"]["realistic_fill_active_capture_before_reprice_rows"] == 0
    assert payload["summary"]["realistic_fill_active_thin_depth_rows"] == 0
    assert payload["summary"]["execution_ready_rows"] == 0
    assert payload["summary"]["execution_not_ready_rows"] == 1
    assert payload["summary"]["execution_historical_book_snapshot_unrecoverable_rows"] == 13
    assert payload["summary"]["execution_historical_orderbook_depth_unrecoverable_rows"] == 4
    assert payload["summary"]["execution_historical_live_no_ask_worse_than_entry_rows"] == 3
    assert payload["summary"]["execution_historical_thin_orderbook_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["execution_historical_after_fact_timing_not_live_eligible_rows"] == 21
    assert payload["summary"]["execution_historical_cancelled_signal_not_live_eligible_rows"] == 21
    assert payload["summary"]["execution_active_missing_full_book_rows"] == 0
    assert payload["summary"]["execution_active_missing_no_depth_rows"] == 1
    assert payload["summary"]["execution_active_live_no_ask_worse_than_entry_rows"] == 2
    assert payload["summary"]["execution_active_thin_no_depth_rows"] == 0
    assert payload["summary"]["execution_active_after_fact_timing_not_live_eligible_rows"] == 2
    assert payload["summary"]["execution_active_cancelled_signal_not_live_eligible_rows"] == 2
    assert payload["summary"]["execution_active_blocker_rows"] == 2
    assert payload["summary"]["execution_historical_only_not_ready_rows"] == 21
    assert payload["summary"]["execution_active_repair_queue"][0]["blocker"] == "live_no_ask_worse_than_paper_entry"
    assert payload["summary"]["execution_active_repair_examples"][0]["icao"] == "RKPK"
    assert payload["summary"]["deal_passport_main_ready_rows"] == 1
    assert payload["summary"]["deal_passport_research_only_rows"] == 2
    assert payload["summary"]["deal_passport_missing_entry_fields"] == {"no_pool_size": 1}
    assert payload["summary"]["bucket_hold_passport_target_rows"] == 4
    assert payload["summary"]["bucket_hold_passport_rows"] == 2
    assert payload["summary"]["bucket_hold_complete_entry_rows"] == 1
    assert payload["summary"]["bucket_hold_rows_to_10_complete_entry"] == 9
    assert payload["summary"]["bucket_hold_missing_entry_fields"] == {"no_pool_size": 1}
    assert payload["summary"]["cancelled_signal_audit_rows"] == 2
    assert payload["summary"]["cancelled_signal_audit_book_rows"] == 2
    assert payload["summary"]["cancelled_signal_audit_by_reason"] == {"repriced_after_cancel": 2}
    assert payload["summary"]["expensive_seed_rows"] == 2
    assert payload["summary"]["expensive_seed_by_cause"] == {"arrived_late_or_after_reprice": 2}
    assert payload["summary"]["late_reprice_rows"] == 1
    assert payload["summary"]["late_reprice_by_lane"] == {"pre_after_fact_capture": 1}
    assert payload["summary"]["early_focus_primary_rows"] == 1
    assert payload["summary"]["early_focus_primary_groups"] == ["US_CENTRAL"]
    assert payload["summary"]["early_focus_group_watch_plan"] == [
        {"timezone_group": "US_CENTRAL", "top_icaos": ["KDAL"], "recommended_kyiv_watch_window": "16:00-22:00 Kyiv"}
    ]
    assert payload["summary"]["capture_timing_late_or_after_fact_rows"] == 1
    assert payload["summary"]["capture_timing_signal_state_blocked_rows"] == 2
    assert payload["summary"]["capture_timing_latest_session_max_load_1m"] == 2.75
    assert payload["summary"]["capture_timing_latest_trigger_duration_seconds"] is None
    assert payload["summary"]["capture_timing_latest_trigger_in_progress"] is True
    assert payload["summary"]["capture_timing_latest_completed_trigger_duration_seconds"] == 70.0
    assert payload["summary"]["capture_timing_next_action"] == "shift earlier"
    assert payload["summary"]["preopen_readiness_launch_guard_status"] == "too_early_wait"
    assert payload["summary"]["preopen_readiness_real_run_allowed_now"] is False
    assert payload["summary"]["preopen_readiness_dry_run_allowed_now"] is True
    assert payload["summary"]["preopen_readiness_recommended_start_at_kyiv"] == "2026-07-05T01:45:00+03:00"
    assert payload["summary"]["preopen_readiness_focus_rows"] == 5
    assert payload["summary"]["preopen_readiness_focus_top_icaos"] == ["WSSS", "WMKK", "ZSPD"]
    rendered = render_markdown(payload)
    assert "Realistic fill historical no-book / active full-book capture" in rendered
    assert "Realistic fill historical no-depth / active depth capture" in rendered
    assert "Realistic fill historical reprice / active pre-reprice capture" in rendered
    assert "Realistic fill historical thin depth / active thin depth" in rendered
    assert "Execution historical unrecoverable / active full-book missing" in rendered
    assert "Execution active blocker / historical-only not-ready rows" in rendered
    assert "live_no_ask_worse_than_paper_entry" in rendered
    assert "RKPK" in rendered
    assert "Execution historical depth unrecoverable / active depth missing" in rendered
    assert "Execution historical worse ask / active worse ask" in rendered
    assert "Execution historical thin depth / active thin depth" in rendered
    assert "Deal passports main-ready/research-only" in rendered
    assert "Bucket-hold passport target/passport/complete/main-ready" in rendered
    assert "Cancelled-signal reasons" in rendered
    assert "Pre-cancelled reprice window plan" in rendered
    assert "Cheap-after-cancel rows" in rendered
    assert "cheap_after_already_cancelled_sequence" in rendered
    assert "Preopen readiness guard/real-run/dry-run" in rendered
    assert "too_early_wait" in rendered
    assert "WSSS" in rendered


def test_daytime_runner_surfaces_fast_quote_radar_reject_diagnostics() -> None:
    payload = build_payload(
        board_runners=[
            (
                "fast_quote_radar",
                lambda: {
                    "read_only": True,
                    "paper_only": True,
                    "summary": {
                        "rows": 2,
                        "fresh_upper_no_rows": 7,
                        "targetable_upper_no_rows": 2,
                        "cheap_no_visible_rows": 1,
                        "quote_missing_rows": 1,
                        "no_not_cheap_now_rows": 0,
                        "rows_with_no_token": 1,
                        "rows_with_no_depth": 1,
                        "repriced_with_book_rows": 2,
                        "near_bucket_repriced_with_book_rows": 1,
                        "repriced_with_book_by_timing": {"watch_only": 1, "late_hold": 1},
                        "repriced_with_book_by_signal_status": {"cancelled": 2},
                        "near_bucket_repriced_examples": [
                            {
                                "icao": "CYYZ",
                                "live_no_price": 0.4,
                                "seed_timing_label": "watch_only",
                            }
                        ],
                        "target_snapshot_examples": [
                            {
                                "radar_status": "no_not_cheap_now",
                                "icao": "EFHK",
                                "local_date": "2026-07-04",
                                "strategy_bucket": 20,
                                "weather_primary_bucket": 16,
                                "live_no_price": 0.57,
                            }
                        ],
                        "target_reject_reasons": {"seed_no_price_too_high": 3, "unknown_city_slug": 2},
                        "target_reject_examples": {
                            "seed_no_price_too_high": [
                                {
                                    "reason": "seed_no_price_too_high",
                                    "icao": "CYYZ",
                                    "local_date": "2026-07-04",
                                    "strategy_bucket": 35,
                                    "weather_primary_bucket": 34,
                                    "seed_no_price": 0.9985,
                                }
                            ]
                        },
                    },
                },
            ),
            ("early_watch", lambda: {"read_only": True, "paper_only": True, "summary": {"watch_rows": 0}}),
            ("early_capture_gap", lambda: {"read_only": True, "paper_only": True, "summary": {}}),
            ("evening_summary", lambda: {"read_only": True, "paper_only": True, "summary": {}}),
        ],
        generated_at_utc="2026-07-04T00:00:00+00:00",
    )
    rendered = render_markdown(payload)

    assert payload["summary"]["fast_quote_radar_fresh_upper_no_rows"] == 7
    assert payload["summary"]["fast_quote_radar_targetable_upper_no_rows"] == 2
    assert payload["summary"]["fast_quote_radar_cheap_no_rows"] == 1
    assert payload["summary"]["fast_quote_radar_target_reject_reasons"] == {
        "seed_no_price_too_high": 3,
        "unknown_city_slug": 2,
    }
    assert payload["summary"]["fast_quote_radar_target_snapshot_examples"][0]["icao"] == "EFHK"
    assert payload["summary"]["fast_quote_radar_target_reject_examples"]["seed_no_price_too_high"][0]["icao"] == "CYYZ"
    assert payload["summary"]["fast_quote_radar_repriced_with_book_rows"] == 2
    assert payload["summary"]["fast_quote_radar_near_bucket_repriced_with_book_rows"] == 1
    assert payload["summary"]["fast_quote_radar_near_bucket_repriced_examples"][0]["icao"] == "CYYZ"
    assert "Fast quote fresh/targetable/rows" in rendered
    assert "Fast quote repriced with book / near-bucket" in rendered
    assert "Fast quote target snapshots" in rendered
    assert "EFHK" in rendered
    assert "seed_no_price_too_high" in rendered
    assert "CYYZ" in rendered


def test_daytime_runner_writes_json_and_markdown(tmp_path: Path) -> None:
    output_json = tmp_path / "runner.json"
    output_md = tmp_path / "runner.md"

    payload = run_weather_market_inertia_daytime_runner(
        output_json=output_json,
        output_md=output_md,
        board_runners=[
            ("candidate", lambda: {"mode": "candidate", "read_only": True, "paper_only": True, "summary": {"rows": 3}}),
            ("early_watch", lambda: {"mode": "early", "read_only": True, "paper_only": True, "summary": {"watch_rows": 2}}),
            ("early_capture_gap", lambda: {"mode": "gap", "read_only": True, "paper_only": True, "summary": {}}),
            ("evening_summary", lambda: {"mode": "summary", "read_only": True, "paper_only": True, "summary": {"verdict": "watch_fresh_candidates"}}),
        ],
    )

    saved = json.loads(output_json.read_text(encoding="utf-8"))
    assert saved["summary"]["verdict"] == payload["summary"]["verdict"]
    assert "Weather Market Inertia Daytime Runner" in output_md.read_text(encoding="utf-8")


def test_daytime_runner_fast_quote_mode_refreshes_upstream_before_capture() -> None:
    names = [name for name, _runner in board_runners_for_mode("fast_quote")]

    assert names[:12] == [
        "bucket_probability_core",
        "thermal_core_candidate_generator",
        "daily_shortlist",
        "pre_helicopter",
        "strategy_decision",
        "strategy_focus",
        "weather_brain_decision",
        "strategy_alignment",
        "polymarket_weather_topology",
        "polymarket_connection_hub",
        "core_vs_market",
        "pre_signal_radar",
    ]
    assert names[12:] == [
        "pre_flip_alert",
        "paper_trade_simulator",
        "fast_quote_radar",
        "expensive_seed",
        "late_reprice",
        "early_focus",
        "quote_capture",
        "early_watch",
        "pre_signal_closeout",
        "raw_watch_closeout",
        "cheap_after_cancel",
        "realistic_fill",
        "capture_timing",
        "preopen_readiness",
        "execution_readiness",
        "deal_passport_journal",
        "deal_passport",
        "bucket_hold_passport",
        "cancelled_signal_audit",
    ]
    assert names.index("strategy_alignment") < names.index("paper_trade_simulator")
    assert names.index("polymarket_connection_hub") < names.index("core_vs_market")
    assert names.index("pre_signal_radar") < names.index("paper_trade_simulator")
    assert names.index("paper_trade_simulator") < names.index("fast_quote_radar")
    assert names.index("early_watch") < names.index("pre_signal_closeout")
    assert names.index("pre_signal_closeout") < names.index("raw_watch_closeout")
    assert names.index("execution_readiness") < names.index("deal_passport_journal")
    assert names.index("deal_passport_journal") < names.index("deal_passport")
    assert names.index("deal_passport") < names.index("bucket_hold_passport")
    assert names.index("bucket_hold_passport") < names.index("cancelled_signal_audit")
    assert "candidate" not in names
    assert "blocker_drilldown" not in names
    assert "evening_summary" not in names


def test_fast_quote_mode_expands_read_only_book_probes(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_radar(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"read_only": True, "paper_only": True, "summary": {}}

    monkeypatch.setattr(
        "scripts.weather_market_inertia_daytime_runner.run_weather_market_inertia_fast_quote_radar",
        fake_radar,
    )

    payload = run_weather_market_inertia_fast_quote_radar_with_expensive_probes()

    assert payload["read_only"] is True
    assert calls == [
        {
            "max_targets": FAST_QUOTE_MODE_MAX_TARGETS,
            "include_raw_watch_replay": True,
            "raw_watch_replay_limit": FAST_QUOTE_MODE_RAW_WATCH_REPLAY_LIMIT,
            "include_expensive_seed_probes": True,
            "expensive_probe_limit": FAST_QUOTE_MODE_EXPENSIVE_PROBE_LIMIT,
            "include_bucket_hold_targets": True,
        }
    ]


def test_full_mode_preserves_direct_cron_probe_coverage_inside_serialized_runner(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_radar(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"read_only": True, "paper_only": True, "summary": {}}

    monkeypatch.setattr(
        "scripts.weather_market_inertia_daytime_runner.run_weather_market_inertia_fast_quote_radar",
        fake_radar,
    )

    run_weather_market_inertia_fast_quote_radar_full_serialized()

    assert calls == [
        {
            "max_targets": FULL_MODE_MAX_TARGETS,
            "include_raw_watch_replay": True,
            "raw_watch_replay_limit": FULL_MODE_RAW_WATCH_REPLAY_LIMIT,
            "include_expensive_seed_probes": True,
            "expensive_probe_limit": FULL_MODE_EXPENSIVE_PROBE_LIMIT,
        }
    ]
    full_runners = dict(board_runners_for_mode("full"))
    assert full_runners["fast_quote_radar"] is run_weather_market_inertia_fast_quote_radar_full_serialized
