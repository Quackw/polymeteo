#!/usr/bin/env python3
"""One-shot daytime runner for weather market-inertia read-only boards.

The runner exists to capture the upper-NO market-inertia shape earlier in the
day. It does not schedule itself, does not promote thresholds, and does not
touch live/TG/risk settings.
"""

from __future__ import annotations

import json
import os
import sys
import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.bucket_probability_core_board import run_bucket_probability_core_board  # noqa: E402
from scripts.core_vs_market_board import run_core_vs_market_board  # noqa: E402
from scripts.polymarket_connection_hub import run_polymarket_connection_hub  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog  # noqa: E402
from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist  # noqa: E402
from scripts.strategy_decision_board import run_strategy_decision_board  # noqa: E402
from scripts.strategy_focus_execution_board import run_strategy_focus_execution_board  # noqa: E402
from scripts.thermal_core_candidate_generator import run_thermal_core_candidate_generator  # noqa: E402
from scripts.weather_core_pre_helicopter_detector import run_weather_core_pre_helicopter_detector  # noqa: E402
from scripts.weather_brain_decision_board import run_weather_brain_decision_board  # noqa: E402
from scripts.weather_brain_strategy_alignment_board import run_weather_brain_strategy_alignment_board  # noqa: E402
from scripts.weather_brain_paper_trade_simulator import (  # noqa: E402
    OUTPUT_JSON as PAPER_SIMULATOR_JSON,
    run_weather_brain_paper_trade_simulator,
)
from scripts.weather_brain_pre_flip_alert_board import (  # noqa: E402
    OUTPUT_JSON as PREFLIP_ALERT_JSON,
    build_payload as build_pre_flip_alert_payload,
    write_outputs as write_pre_flip_alert_outputs,
)
from scripts.weather_market_inertia_blocker_drilldown_board import (  # noqa: E402
    OUTPUT_JSON as DRILLDOWN_JSON,
    run_weather_market_inertia_blocker_drilldown_board,
)
from scripts.weather_market_inertia_candidate_board import (  # noqa: E402
    OUTPUT_JSON as CANDIDATE_JSON,
    run_weather_market_inertia_candidate_board,
)
from scripts.weather_market_inertia_cheap_after_cancel_board import (  # noqa: E402
    OUTPUT_JSON as CHEAP_AFTER_CANCEL_JSON,
    run_weather_market_inertia_cheap_after_cancel_board,
)
from scripts.weather_market_inertia_early_capture_gap_board import (  # noqa: E402
    OUTPUT_JSON as GAP_JSON,
    run_weather_market_inertia_early_capture_gap_board,
)
from scripts.weather_market_inertia_early_watch_board import (  # noqa: E402
    OUTPUT_JSON as EARLY_WATCH_JSON,
    run_weather_market_inertia_early_watch_board,
)
from scripts.weather_market_inertia_evening_summary_board import (  # noqa: E402
    OUTPUT_JSON as EVENING_SUMMARY_JSON,
    run_weather_market_inertia_evening_summary_board,
)
from scripts.weather_market_inertia_execution_readiness_board import (  # noqa: E402
    OUTPUT_JSON as EXECUTION_READINESS_JSON,
    run_weather_market_inertia_execution_readiness_board,
)
from scripts.weather_market_inertia_expensive_seed_board import (  # noqa: E402
    OUTPUT_JSON as EXPENSIVE_SEED_JSON,
    run_weather_market_inertia_expensive_seed_board,
)
from scripts.weather_market_inertia_early_focus_board import (  # noqa: E402
    OUTPUT_JSON as EARLY_FOCUS_JSON,
    run_weather_market_inertia_early_focus_board,
)
from scripts.weather_market_inertia_fast_quote_radar import (  # noqa: E402
    OUTPUT_JSON as FAST_QUOTE_RADAR_JSON,
    run_weather_market_inertia_fast_quote_radar,
)
from scripts.weather_market_inertia_late_reprice_board import (  # noqa: E402
    OUTPUT_JSON as LATE_REPRICE_JSON,
    run_weather_market_inertia_late_reprice_board,
)
from scripts.weather_market_inertia_pre_signal_radar import (  # noqa: E402
    OUTPUT_JSON as PRE_SIGNAL_RADAR_JSON,
    run_weather_market_inertia_pre_signal_radar,
)
from scripts.weather_market_inertia_pre_signal_closeout_board import (  # noqa: E402
    OUTPUT_JSON as PRE_SIGNAL_CLOSEOUT_JSON,
    run_weather_market_inertia_pre_signal_closeout_board,
)
from scripts.weather_market_inertia_quote_capture_board import (  # noqa: E402
    OUTPUT_JSON as QUOTE_CAPTURE_JSON,
    run_weather_market_inertia_quote_capture_board,
)
from scripts.weather_market_inertia_raw_watch_closeout_board import (  # noqa: E402
    OUTPUT_JSON as RAW_WATCH_CLOSEOUT_JSON,
    run_weather_market_inertia_raw_watch_closeout_board,
)
from scripts.weather_market_inertia_realistic_fill_board import (  # noqa: E402
    OUTPUT_JSON as REALISTIC_FILL_JSON,
    run_weather_market_inertia_realistic_fill_board,
)
from scripts.weather_market_inertia_capture_timing_board import (  # noqa: E402
    OUTPUT_JSON as CAPTURE_TIMING_JSON,
    run_weather_market_inertia_capture_timing_board,
)
from scripts.weather_market_inertia_cancelled_signal_audit_board import (  # noqa: E402
    OUTPUT_JSON as CANCELLED_SIGNAL_AUDIT_JSON,
    run_weather_market_inertia_cancelled_signal_audit_board,
)
from scripts.weather_market_inertia_bucket_hold_passport_board import (  # noqa: E402
    OUTPUT_JSON as BUCKET_HOLD_PASSPORT_JSON,
    run_weather_market_inertia_bucket_hold_passport_board,
)
from scripts.weather_market_inertia_deal_passport_board import (  # noqa: E402
    OUTPUT_JSON as DEAL_PASSPORT_JSON,
    run_weather_market_inertia_deal_passport_board,
)
from scripts.weather_market_inertia_deal_passport_journal import (  # noqa: E402
    OUTPUT_JSON as DEAL_PASSPORT_JOURNAL_JSON,
    run_weather_market_inertia_deal_passport_journal,
)
from scripts.weather_market_inertia_preopen_readiness_board import (  # noqa: E402
    OUTPUT_JSON as PREOPEN_READINESS_JSON,
    run_weather_market_inertia_preopen_readiness_board,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_daytime_runner.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_daytime_runner.md"

BoardRunner = Callable[[], Mapping[str, Any]]
DEFAULT_RUNNER_MODE = "full"
FAST_QUOTE_MODE_MAX_TARGETS = 10
FAST_QUOTE_MODE_EXPENSIVE_PROBE_LIMIT = 9
FAST_QUOTE_MODE_RAW_WATCH_REPLAY_LIMIT = 4
FULL_MODE_MAX_TARGETS = 16
FULL_MODE_EXPENSIVE_PROBE_LIMIT = 9
FULL_MODE_RAW_WATCH_REPLAY_LIMIT = 4


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def run_weather_brain_pre_flip_alert_board() -> dict[str, Any]:
    payload = build_pre_flip_alert_payload()
    write_pre_flip_alert_outputs(payload)
    return payload


def run_weather_market_inertia_quote_capture_with_liquidity() -> dict[str, Any]:
    return run_weather_market_inertia_quote_capture_board(enrich_liquidity=True)


def run_weather_market_inertia_fast_quote_radar_with_expensive_probes() -> dict[str, Any]:
    return run_weather_market_inertia_fast_quote_radar(
        max_targets=FAST_QUOTE_MODE_MAX_TARGETS,
        include_raw_watch_replay=True,
        raw_watch_replay_limit=FAST_QUOTE_MODE_RAW_WATCH_REPLAY_LIMIT,
        include_bucket_hold_targets=True,
        include_expensive_seed_probes=True,
        expensive_probe_limit=FAST_QUOTE_MODE_EXPENSIVE_PROBE_LIMIT,
    )


def run_weather_market_inertia_fast_quote_radar_full_serialized() -> dict[str, Any]:
    """Preserve the former direct-cron coverage inside the serialized full run."""
    return run_weather_market_inertia_fast_quote_radar(
        max_targets=FULL_MODE_MAX_TARGETS,
        include_raw_watch_replay=True,
        raw_watch_replay_limit=FULL_MODE_RAW_WATCH_REPLAY_LIMIT,
        include_expensive_seed_probes=True,
        expensive_probe_limit=FULL_MODE_EXPENSIVE_PROBE_LIMIT,
    )


def upstream_board_runners() -> list[tuple[str, BoardRunner]]:
    return [
        ("bucket_probability_core", run_bucket_probability_core_board),
        ("thermal_core_candidate_generator", run_thermal_core_candidate_generator),
        ("daily_shortlist", run_daily_shortlist),
        ("pre_helicopter", run_weather_core_pre_helicopter_detector),
        ("strategy_decision", run_strategy_decision_board),
        ("strategy_focus", run_strategy_focus_execution_board),
        ("weather_brain_decision", run_weather_brain_decision_board),
        ("strategy_alignment", run_weather_brain_strategy_alignment_board),
        ("polymarket_weather_topology", run_polymarket_weather_topology_watchdog),
        ("polymarket_connection_hub", run_polymarket_connection_hub),
        ("core_vs_market", run_core_vs_market_board),
        ("pre_signal_radar", run_weather_market_inertia_pre_signal_radar),
    ]


def default_board_runners() -> list[tuple[str, BoardRunner]]:
    return upstream_board_runners() + [
        ("pre_flip_alert", run_weather_brain_pre_flip_alert_board),
        ("paper_trade_simulator", run_weather_brain_paper_trade_simulator),
        ("fast_quote_radar", run_weather_market_inertia_fast_quote_radar_full_serialized),
        ("expensive_seed", run_weather_market_inertia_expensive_seed_board),
        ("late_reprice", run_weather_market_inertia_late_reprice_board),
        ("early_focus", run_weather_market_inertia_early_focus_board),
        ("quote_capture", run_weather_market_inertia_quote_capture_with_liquidity),
        ("candidate", run_weather_market_inertia_candidate_board),
        ("blocker_drilldown", run_weather_market_inertia_blocker_drilldown_board),
        ("early_watch", run_weather_market_inertia_early_watch_board),
        ("pre_signal_closeout", run_weather_market_inertia_pre_signal_closeout_board),
        ("raw_watch_closeout", run_weather_market_inertia_raw_watch_closeout_board),
        ("cheap_after_cancel", run_weather_market_inertia_cheap_after_cancel_board),
        ("realistic_fill", run_weather_market_inertia_realistic_fill_board),
        ("capture_timing", run_weather_market_inertia_capture_timing_board),
        ("preopen_readiness", run_weather_market_inertia_preopen_readiness_board),
        ("execution_readiness", run_weather_market_inertia_execution_readiness_board),
        ("deal_passport_journal", run_weather_market_inertia_deal_passport_journal),
        ("deal_passport", run_weather_market_inertia_deal_passport_board),
        ("bucket_hold_passport", run_weather_market_inertia_bucket_hold_passport_board),
        ("cancelled_signal_audit", run_weather_market_inertia_cancelled_signal_audit_board),
        ("early_capture_gap", run_weather_market_inertia_early_capture_gap_board),
        ("evening_summary", run_weather_market_inertia_evening_summary_board),
    ]


def board_runners_for_mode(mode: str) -> list[tuple[str, BoardRunner]]:
    normalized = str(mode or DEFAULT_RUNNER_MODE).strip().lower()
    if normalized in {"", DEFAULT_RUNNER_MODE}:
        return default_board_runners()
    if normalized == "fast_quote":
        return upstream_board_runners() + [
            ("pre_flip_alert", run_weather_brain_pre_flip_alert_board),
            ("paper_trade_simulator", run_weather_brain_paper_trade_simulator),
            ("fast_quote_radar", run_weather_market_inertia_fast_quote_radar_with_expensive_probes),
            ("expensive_seed", run_weather_market_inertia_expensive_seed_board),
            ("late_reprice", run_weather_market_inertia_late_reprice_board),
            ("early_focus", run_weather_market_inertia_early_focus_board),
            ("quote_capture", run_weather_market_inertia_quote_capture_with_liquidity),
            ("early_watch", run_weather_market_inertia_early_watch_board),
            ("pre_signal_closeout", run_weather_market_inertia_pre_signal_closeout_board),
            ("raw_watch_closeout", run_weather_market_inertia_raw_watch_closeout_board),
            ("cheap_after_cancel", run_weather_market_inertia_cheap_after_cancel_board),
            ("realistic_fill", run_weather_market_inertia_realistic_fill_board),
            ("capture_timing", run_weather_market_inertia_capture_timing_board),
            ("preopen_readiness", run_weather_market_inertia_preopen_readiness_board),
            ("execution_readiness", run_weather_market_inertia_execution_readiness_board),
            ("deal_passport_journal", run_weather_market_inertia_deal_passport_journal),
            ("deal_passport", run_weather_market_inertia_deal_passport_board),
            ("bucket_hold_passport", run_weather_market_inertia_bucket_hold_passport_board),
            ("cancelled_signal_audit", run_weather_market_inertia_cancelled_signal_audit_board),
        ]
    raise ValueError(f"unknown market-inertia daytime runner mode: {mode}")


def verdict_for(
    *,
    early_watch_rows: int,
    raw_after_fact_watch_rows: int,
    priority_fix: str | None,
    evening_verdict: str | None,
) -> tuple[str, str]:
    if early_watch_rows > 0:
        return "early_watch_visible", "fresh early-watch rows exist; keep read-only and track closeout"
    if raw_after_fact_watch_rows > 0:
        return "raw_after_fact_watch_visible", "fresh raw after-fact upper-NO quote shapes exist; track separately, no promotion"
    if priority_fix in {"capture_quotes_before_after_fact_move", "run_scan_before_late_hold"}:
        return "needs_earlier_intraday_capture", "run this runner before late/after-fact states dominate"
    if evening_verdict:
        return str(evening_verdict), "use evening summary verdict; no fresh early-watch rows yet"
    return "wait_for_signal", "no market-inertia signal visible in current artifacts"


def build_payload(
    *,
    board_runners: list[tuple[str, BoardRunner]] | None = None,
    runner_mode: str = DEFAULT_RUNNER_MODE,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    executed: list[dict[str, Any]] = []
    payloads: dict[str, Mapping[str, Any]] = {}
    resolved_runners = board_runners or board_runners_for_mode(runner_mode)
    for name, runner in resolved_runners:
        board_payload = runner()
        payloads[name] = board_payload
        executed.append(
            {
                "name": name,
                "mode": board_payload.get("mode"),
                "read_only": bool(board_payload.get("read_only")),
                "paper_only": bool(board_payload.get("paper_only")),
            }
        )

    candidate = summary(payloads.get("candidate", {}))
    quote_capture = summary(payloads.get("quote_capture", {}))
    pre_signal_radar = summary(payloads.get("pre_signal_radar", {}))
    fast_quote_radar = summary(payloads.get("fast_quote_radar", {}))
    expensive_seed = summary(payloads.get("expensive_seed", {}))
    late_reprice = summary(payloads.get("late_reprice", {}))
    early_focus = summary(payloads.get("early_focus", {}))
    early = summary(payloads.get("early_watch", {}))
    pre_signal_closeout = summary(payloads.get("pre_signal_closeout", {}))
    raw_closeout = summary(payloads.get("raw_watch_closeout", {}))
    cheap_after_cancel = summary(payloads.get("cheap_after_cancel", {}))
    realistic_fill = summary(payloads.get("realistic_fill", {}))
    capture_timing = summary(payloads.get("capture_timing", {}))
    preopen_readiness = summary(payloads.get("preopen_readiness", {}))
    execution = summary(payloads.get("execution_readiness", {}))
    deal_passport_journal = summary(payloads.get("deal_passport_journal", {}))
    deal_passport = summary(payloads.get("deal_passport", {}))
    bucket_hold_passport = summary(payloads.get("bucket_hold_passport", {}))
    cancelled_signal_audit = summary(payloads.get("cancelled_signal_audit", {}))
    gap = summary(payloads.get("early_capture_gap", {}))
    evening = summary(payloads.get("evening_summary", {}))

    early_watch_rows = int(early.get("watch_rows") or 0)
    raw_after_fact_watch_rows = int(early.get("raw_after_fact_watch_rows") or 0)
    priority_fix = str(gap.get("priority_fix") or "")
    verdict, next_action = verdict_for(
        early_watch_rows=early_watch_rows,
        raw_after_fact_watch_rows=raw_after_fact_watch_rows,
        priority_fix=priority_fix,
        evening_verdict=str(evening.get("verdict") or ""),
    )

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_daytime_runner",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "runner_mode": runner_mode,
            "verdict": verdict,
            "next_action": next_action,
            "candidate_rows": candidate.get("rows", 0),
            "pre_signal_radar_rows": pre_signal_radar.get("rows", 0),
            "pre_signal_radar_candidate_forming_rows": pre_signal_radar.get("candidate_forming_rows", 0),
            "pre_signal_radar_cheap_no_before_signal_rows": pre_signal_radar.get(
                "cheap_no_before_signal_rows", 0
            ),
            "pre_signal_radar_quote_missing_rows": pre_signal_radar.get("quote_missing_rows", 0),
            "pre_signal_radar_no_not_cheap_now_rows": pre_signal_radar.get("no_not_cheap_now_rows", 0),
            "pre_signal_radar_rows_with_no_token": pre_signal_radar.get("rows_with_no_token", 0),
            "pre_signal_radar_rows_with_no_depth": pre_signal_radar.get("rows_with_no_depth", 0),
            "pre_signal_radar_by_status": pre_signal_radar.get("by_pre_signal_status", {}),
            "pre_signal_radar_by_execution_proof": pre_signal_radar.get("by_execution_proof_status", {}),
            "pre_signal_radar_target_reject_reasons": pre_signal_radar.get(
                "pre_signal_target_reject_reasons", {}
            ),
            "pre_signal_radar_target_snapshot_examples": pre_signal_radar.get("target_snapshot_examples", []),
            "fast_quote_radar_rows": fast_quote_radar.get("rows", 0),
            "fast_quote_radar_fresh_upper_no_rows": fast_quote_radar.get("fresh_upper_no_rows", 0),
            "fast_quote_radar_targetable_upper_no_rows": fast_quote_radar.get("targetable_upper_no_rows", 0),
            "fast_quote_radar_cheap_no_rows": fast_quote_radar.get("cheap_no_visible_rows", 0),
            "fast_quote_radar_quote_missing_rows": fast_quote_radar.get("quote_missing_rows", 0),
            "fast_quote_radar_no_not_cheap_now_rows": fast_quote_radar.get("no_not_cheap_now_rows", 0),
            "fast_quote_radar_rows_with_no_token": fast_quote_radar.get("rows_with_no_token", 0),
            "fast_quote_radar_rows_with_no_depth": fast_quote_radar.get("rows_with_no_depth", 0),
            "fast_quote_radar_by_target_source": fast_quote_radar.get("by_target_source", {}),
            "fast_quote_radar_expensive_seed_probe_rows": fast_quote_radar.get("expensive_seed_probe_rows", 0),
            "fast_quote_radar_missing_seed_probe_rows": fast_quote_radar.get("missing_seed_probe_rows", 0),
            "fast_quote_radar_repriced_with_book_rows": fast_quote_radar.get("repriced_with_book_rows", 0),
            "fast_quote_radar_near_bucket_repriced_with_book_rows": fast_quote_radar.get(
                "near_bucket_repriced_with_book_rows", 0
            ),
            "fast_quote_radar_repriced_with_book_by_timing": fast_quote_radar.get(
                "repriced_with_book_by_timing", {}
            ),
            "fast_quote_radar_repriced_with_book_by_signal_status": fast_quote_radar.get(
                "repriced_with_book_by_signal_status", {}
            ),
            "fast_quote_radar_near_bucket_repriced_examples": fast_quote_radar.get(
                "near_bucket_repriced_examples", []
            ),
            "fast_quote_radar_target_reject_reasons": fast_quote_radar.get("target_reject_reasons", {}),
            "fast_quote_radar_target_reject_examples": fast_quote_radar.get("target_reject_examples", {}),
            "fast_quote_radar_target_snapshot_examples": fast_quote_radar.get("target_snapshot_examples", []),
            "expensive_seed_rows": expensive_seed.get("rows", 0),
            "expensive_seed_by_cause": expensive_seed.get("by_likely_cause", {}),
            "expensive_seed_by_timing": expensive_seed.get("by_timing_group", {}),
            "late_reprice_rows": late_reprice.get("rows", 0),
            "late_reprice_by_lane": late_reprice.get("by_capture_lane", {}),
            "late_reprice_by_timezone_group": late_reprice.get("by_timezone_group", {}),
            "early_focus_rows": early_focus.get("rows", 0),
            "early_focus_primary_rows": early_focus.get("primary_focus_rows", 0),
            "early_focus_primary_groups": early_focus.get("primary_focus_groups", []),
            "early_focus_groups": early_focus.get("focus_groups", []),
            "early_focus_group_watch_plan": early_focus.get("group_watch_plan", []),
            "early_focus_next_action": early_focus.get("next_action"),
            "quote_capture_rows": quote_capture.get("rows", 0),
            "quote_capture_raw_rows": quote_capture.get("raw_quote_visible_rows", 0),
            "quote_capture_after_fact_rows": quote_capture.get("blocked_after_fact_rows", 0),
            "quote_capture_liquidity_snapshot_rows": quote_capture.get("liquidity_snapshot_rows", 0),
            "quote_capture_rows_with_no_depth": quote_capture.get("rows_with_no_depth", 0),
            "blocked_would_win_rows": candidate.get("blocked_would_win_rows", 0),
            "pending_truth_rows": candidate.get("pending_truth_rows", 0),
            "early_watch_rows": early_watch_rows,
            "raw_after_fact_watch_rows": raw_after_fact_watch_rows,
            "fast_quote_radar_watch_rows": early.get("fast_quote_radar_watch_rows", 0),
            "pre_cancelled_reprice_focus_rows": early.get("pre_cancelled_reprice_focus_rows", 0),
            "pre_cancelled_reprice_focus_by_timing": early.get("pre_cancelled_reprice_focus_by_timing", {}),
            "pre_cancelled_reprice_focus_by_signal_status": early.get(
                "pre_cancelled_reprice_focus_by_signal_status", {}
            ),
            "pre_cancelled_reprice_focus_examples": early.get("pre_cancelled_reprice_focus_examples", []),
            "pre_cancelled_reprice_focus_window_plan": early.get(
                "pre_cancelled_reprice_focus_window_plan", []
            ),
            "total_watch_rows": early.get("total_watch_rows", early_watch_rows + raw_after_fact_watch_rows),
            "early_watch_total_output_rows": early.get("total_output_rows", 0),
            "pre_signal_closeout_rows": pre_signal_closeout.get("rows", 0),
            "pre_signal_closeout_closed_rows": pre_signal_closeout.get("closed_rows", 0),
            "pre_signal_closeout_pending_truth_rows": pre_signal_closeout.get("pending_truth_rows", 0),
            "pre_signal_closeout_wins": pre_signal_closeout.get("wins", 0),
            "pre_signal_closeout_losses": pre_signal_closeout.get("losses", 0),
            "pre_signal_closeout_win_rate": pre_signal_closeout.get("win_rate"),
            "pre_signal_closeout_pnl_usd": pre_signal_closeout.get("paper_pnl_usd", 0),
            "pre_signal_closeout_sample_stage": pre_signal_closeout.get("sample_stage"),
            "pre_signal_closeout_rows_to_10": pre_signal_closeout.get("rows_to_10", 0),
            "pre_signal_closeout_rows_to_25": pre_signal_closeout.get("rows_to_25", 0),
            "pre_signal_closeout_rows_to_40": pre_signal_closeout.get("rows_to_40", 0),
            "pre_signal_closeout_rows_with_no_token": pre_signal_closeout.get("rows_with_no_token", 0),
            "pre_signal_closeout_rows_with_no_depth": pre_signal_closeout.get("rows_with_no_depth", 0),
            "pre_signal_closeout_complete_execution_proof_rows": pre_signal_closeout.get(
                "complete_execution_proof_rows", 0
            ),
            "pre_signal_closeout_incomplete_execution_proof_rows": pre_signal_closeout.get(
                "incomplete_execution_proof_rows", 0
            ),
            "raw_watch_closeout_rows": raw_closeout.get("rows", 0),
            "raw_watch_closed_rows": raw_closeout.get("closed_rows", 0),
            "raw_watch_pending_truth_rows": raw_closeout.get("pending_truth_rows", 0),
            "raw_watch_wins": raw_closeout.get("wins", 0),
            "raw_watch_losses": raw_closeout.get("losses", 0),
            "raw_watch_pnl_usd": raw_closeout.get("paper_pnl_usd", 0),
            "cheap_after_cancel_rows": cheap_after_cancel.get("cheap_after_cancel_rows", 0),
            "cheap_after_cancel_by_pattern": cheap_after_cancel.get("by_pattern", {}),
            "cheap_after_cancel_top_icaos": cheap_after_cancel.get("top_icaos", []),
            "cheap_after_cancel_examples": cheap_after_cancel.get("examples", []),
            "cheap_after_cancel_next_action": cheap_after_cancel.get("next_action"),
            "realistic_fill_rows": realistic_fill.get("rows", 0),
            "realistic_fill_proven_rows": realistic_fill.get("proven_direction_and_fill_rows", 0),
            "realistic_fill_wait_truth_rows": realistic_fill.get("fill_plausible_wait_truth_rows", 0),
            "realistic_fill_unproven_win_rows": realistic_fill.get("direction_win_fill_unproven_rows", 0),
            "realistic_fill_by_evidence_status": realistic_fill.get("by_evidence_status", {}),
            "realistic_fill_unproven_win_repair_lanes": realistic_fill.get("unproven_win_repair_lanes", {}),
            "realistic_fill_historical_no_book_unrecoverable_rows": realistic_fill.get(
                "historical_no_book_unrecoverable_rows", 0
            ),
            "realistic_fill_historical_no_depth_unrecoverable_rows": realistic_fill.get(
                "historical_no_depth_unrecoverable_rows", 0
            ),
            "realistic_fill_historical_repriced_unrecoverable_rows": realistic_fill.get(
                "historical_repriced_unrecoverable_rows", 0
            ),
            "realistic_fill_historical_thin_depth_unrecoverable_rows": realistic_fill.get(
                "historical_thin_depth_unrecoverable_rows", 0
            ),
            "realistic_fill_active_capture_full_book_rows": realistic_fill.get("active_capture_full_book_rows", 0),
            "realistic_fill_active_capture_no_depth_rows": realistic_fill.get("active_capture_no_depth_rows", 0),
            "realistic_fill_active_capture_before_reprice_rows": realistic_fill.get(
                "active_capture_before_reprice_rows", 0
            ),
            "realistic_fill_active_thin_depth_rows": realistic_fill.get("active_thin_depth_rows", 0),
            "realistic_fill_top_unproven_win_repair_examples": realistic_fill.get("top_unproven_win_repair_examples", []),
            "capture_timing_rows": capture_timing.get("rows", 0),
            "capture_timing_early_visible_rows": capture_timing.get("early_visible_rows", 0),
            "capture_timing_late_or_after_fact_rows": capture_timing.get("late_or_after_fact_rows", 0),
            "capture_timing_signal_state_blocked_rows": capture_timing.get("signal_state_blocked_rows", 0),
            "capture_timing_loop_trigger_runs": capture_timing.get("loop_trigger_runs", 0),
            "capture_timing_loop_skipped_high_load": capture_timing.get("loop_skipped_high_load", 0),
            "capture_timing_trigger_status_done": capture_timing.get("trigger_status_done", 0),
            "capture_timing_trigger_status_lock_busy_skip": capture_timing.get("trigger_status_lock_busy_skip", 0),
            "capture_timing_trigger_status_failed": capture_timing.get("trigger_status_failed", 0),
            "capture_timing_latest_session_started_at_utc": capture_timing.get("latest_session_started_at_utc"),
            "capture_timing_latest_session_interval_seconds": capture_timing.get("latest_session_interval_seconds"),
            "capture_timing_latest_session_max_load_1m": capture_timing.get("latest_session_max_load_1m"),
            "capture_timing_latest_session_trigger_runs": capture_timing.get("latest_session_trigger_runs", 0),
            "capture_timing_latest_session_skipped_high_load": capture_timing.get("latest_session_skipped_high_load", 0),
            "capture_timing_latest_trigger_started_at_utc": capture_timing.get("latest_trigger_started_at_utc"),
            "capture_timing_latest_trigger_done_at_utc": capture_timing.get("latest_trigger_done_at_utc"),
            "capture_timing_latest_trigger_duration_seconds": capture_timing.get("latest_trigger_duration_seconds"),
            "capture_timing_latest_trigger_in_progress": capture_timing.get("latest_trigger_in_progress", False),
            "capture_timing_latest_completed_trigger_started_at_utc": capture_timing.get("latest_completed_trigger_started_at_utc"),
            "capture_timing_latest_completed_trigger_done_at_utc": capture_timing.get("latest_completed_trigger_done_at_utc"),
            "capture_timing_latest_completed_trigger_duration_seconds": capture_timing.get("latest_completed_trigger_duration_seconds"),
            "capture_timing_next_action": capture_timing.get("next_action"),
            "preopen_readiness_profile": preopen_readiness.get("profile"),
            "preopen_readiness_timezone_group": preopen_readiness.get("timezone_group"),
            "preopen_readiness_launch_guard_status": preopen_readiness.get("launch_guard_status"),
            "preopen_readiness_real_run_allowed_now": preopen_readiness.get("real_run_allowed_now", False),
            "preopen_readiness_dry_run_allowed_now": preopen_readiness.get("dry_run_allowed_now", False),
            "preopen_readiness_recommended_start_at_kyiv": preopen_readiness.get("recommended_start_at_kyiv"),
            "preopen_readiness_target_window_start_at_kyiv": preopen_readiness.get("target_window_start_at_kyiv"),
            "preopen_readiness_target_window_end_at_kyiv": preopen_readiness.get("target_window_end_at_kyiv"),
            "preopen_readiness_minutes_until_recommended_start": preopen_readiness.get(
                "minutes_until_recommended_start"
            ),
            "preopen_readiness_focus_rows": preopen_readiness.get("focus_rows", 0),
            "preopen_readiness_focus_top_icaos": preopen_readiness.get("focus_top_icaos", []),
            "preopen_readiness_focus_min_live_no_price": preopen_readiness.get("focus_min_live_no_price"),
            "preopen_readiness_next_action": preopen_readiness.get("next_action"),
            "execution_ready_rows": execution.get("execution_evidence_present_rows", 0),
            "execution_not_ready_rows": execution.get("not_execution_ready_rows", 0),
            "execution_rows_with_no_token": execution.get("rows_with_no_token", 0),
            "execution_rows_with_no_depth": execution.get("rows_with_no_depth", 0),
            "execution_historical_book_snapshot_unrecoverable_rows": execution.get(
                "historical_book_snapshot_unrecoverable_rows", 0
            ),
            "execution_historical_orderbook_depth_unrecoverable_rows": execution.get(
                "historical_orderbook_depth_unrecoverable_rows", 0
            ),
            "execution_historical_live_no_ask_worse_than_entry_rows": execution.get(
                "historical_live_no_ask_worse_than_entry_rows", 0
            ),
            "execution_historical_thin_orderbook_depth_unrecoverable_rows": execution.get(
                "historical_thin_orderbook_depth_unrecoverable_rows", 0
            ),
            "execution_historical_after_fact_timing_not_live_eligible_rows": execution.get(
                "historical_after_fact_timing_not_live_eligible_rows", 0
            ),
            "execution_historical_cancelled_signal_not_live_eligible_rows": execution.get(
                "historical_cancelled_signal_not_live_eligible_rows", 0
            ),
            "execution_active_missing_full_book_rows": execution.get("active_missing_full_book_rows", 0),
            "execution_active_missing_no_depth_rows": execution.get("active_missing_no_depth_rows", 0),
            "execution_active_live_no_ask_worse_than_entry_rows": execution.get(
                "active_live_no_ask_worse_than_entry_rows", 0
            ),
            "execution_active_thin_no_depth_rows": execution.get("active_thin_no_depth_rows", 0),
            "execution_active_after_fact_timing_not_live_eligible_rows": execution.get(
                "active_after_fact_timing_not_live_eligible_rows", 0
            ),
            "execution_active_cancelled_signal_not_live_eligible_rows": execution.get(
                "active_cancelled_signal_not_live_eligible_rows", 0
            ),
            "execution_active_blocker_rows": execution.get("active_execution_blocker_rows", 0),
            "execution_historical_only_not_ready_rows": execution.get("historical_only_not_ready_rows", 0),
            "execution_active_repair_queue": execution.get("active_execution_repair_queue", []),
            "execution_active_repair_examples": execution.get("active_execution_repair_examples", []),
            "top_execution_blockers": execution.get("top_execution_blockers", {}),
            "deal_passport_rows": deal_passport.get("rows", 0),
            "deal_passport_journal_rows": deal_passport_journal.get("rows", 0),
            "deal_passport_journal_appended_rows": deal_passport_journal.get("appended_rows", 0),
            "deal_passport_journal_main_ready_rows": deal_passport_journal.get("main_assessment_ready_rows", 0),
            "deal_passport_journal_complete_entry_rows": deal_passport_journal.get("complete_entry_passport_rows", 0),
            "deal_passport_journal_missing_entry_fields": deal_passport_journal.get("top_missing_entry_fields", {}),
            "deal_passport_main_ready_rows": deal_passport.get("main_assessment_ready_rows", 0),
            "deal_passport_research_only_rows": deal_passport.get("research_only_rows", 0),
            "deal_passport_complete_entry_rows": deal_passport.get("complete_entry_passport_rows", 0),
            "deal_passport_incomplete_entry_rows": deal_passport.get("incomplete_entry_passport_rows", 0),
            "deal_passport_research_only_reasons": deal_passport.get("top_research_only_reasons", {}),
            "deal_passport_missing_entry_fields": deal_passport.get("top_missing_entry_fields", {}),
            "bucket_hold_passport_target_rows": bucket_hold_passport.get("target_strategy_alignment_rows", 0),
            "bucket_hold_passport_rows": bucket_hold_passport.get("passport_rows", 0),
            "bucket_hold_complete_entry_rows": bucket_hold_passport.get("complete_entry_passport_rows", 0),
            "bucket_hold_main_ready_rows": bucket_hold_passport.get("main_assessment_ready_rows", 0),
            "bucket_hold_trusted_pnl_usd": bucket_hold_passport.get("trusted_bucket_hold_paper_pnl_usd", 0),
            "bucket_hold_rows_to_10_complete_entry": bucket_hold_passport.get("rows_to_10_complete_entry", 10),
            "bucket_hold_rows_to_20_complete_entry": bucket_hold_passport.get("rows_to_20_complete_entry", 20),
            "bucket_hold_rows_to_10_main_ready": bucket_hold_passport.get("rows_to_10_main_ready", 10),
            "bucket_hold_rows_to_20_main_ready": bucket_hold_passport.get("rows_to_20_main_ready", 20),
            "bucket_hold_missing_entry_fields": bucket_hold_passport.get("top_missing_entry_fields", {}),
            "cancelled_signal_audit_rows": cancelled_signal_audit.get("rows", 0),
            "cancelled_signal_audit_book_rows": cancelled_signal_audit.get("book_rows", 0),
            "cancelled_signal_audit_depth_rows": cancelled_signal_audit.get("depth_rows", 0),
            "cancelled_signal_audit_cheap_or_book_after_cancel_rows": cancelled_signal_audit.get(
                "cheap_or_book_after_cancel_rows", 0
            ),
            "cancelled_signal_audit_by_reason": cancelled_signal_audit.get("by_reason", {}),
            "cancelled_signal_audit_window_plan": cancelled_signal_audit.get("window_plan", []),
            "priority_fix": priority_fix or None,
            "evening_summary_verdict": evening.get("verdict"),
            "upstream_refresh_boards": [
                item["name"]
                for item in executed
                if item["name"] in {"pre_flip_alert", "paper_trade_simulator"}
            ],
            "boards_executed": [item["name"] for item in executed],
        },
        "boards": executed,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_runner": False,
            "tg_eligible_by_this_runner": False,
            "money_lane_counter_changed": False,
            "scheduling_changed_by_this_runner": False,
        },
        "output_paths": {
            "preflip_alert_json": str(PREFLIP_ALERT_JSON),
            "paper_simulator_json": str(PAPER_SIMULATOR_JSON),
            "fast_quote_radar_json": str(FAST_QUOTE_RADAR_JSON),
            "pre_signal_radar_json": str(PRE_SIGNAL_RADAR_JSON),
            "pre_signal_closeout_json": str(PRE_SIGNAL_CLOSEOUT_JSON),
            "expensive_seed_json": str(EXPENSIVE_SEED_JSON),
            "late_reprice_json": str(LATE_REPRICE_JSON),
            "early_focus_json": str(EARLY_FOCUS_JSON),
            "quote_capture_json": str(QUOTE_CAPTURE_JSON),
            "candidate_json": str(CANDIDATE_JSON),
            "drilldown_json": str(DRILLDOWN_JSON),
            "early_watch_json": str(EARLY_WATCH_JSON),
            "raw_watch_closeout_json": str(RAW_WATCH_CLOSEOUT_JSON),
            "cheap_after_cancel_json": str(CHEAP_AFTER_CANCEL_JSON),
            "realistic_fill_json": str(REALISTIC_FILL_JSON),
            "capture_timing_json": str(CAPTURE_TIMING_JSON),
            "preopen_readiness_json": str(PREOPEN_READINESS_JSON),
            "execution_readiness_json": str(EXECUTION_READINESS_JSON),
            "deal_passport_journal_json": str(DEAL_PASSPORT_JOURNAL_JSON),
            "deal_passport_json": str(DEAL_PASSPORT_JSON),
            "bucket_hold_passport_json": str(BUCKET_HOLD_PASSPORT_JSON),
            "cancelled_signal_audit_json": str(CANCELLED_SIGNAL_AUDIT_JSON),
            "early_capture_gap_json": str(GAP_JSON),
            "evening_summary_json": str(EVENING_SUMMARY_JSON),
            "runner_json": str(OUTPUT_JSON),
            "runner_md": str(OUTPUT_MD),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    return "\n".join(
        [
            "# Weather Market Inertia Daytime Runner",
            "",
            f"Generated: `{payload.get('generated_at_utc')}`",
            "",
            "Mode: **read-only one-shot daytime runner**. No scheduler, no promotion, no Telegram/live eligibility.",
            "",
            f"- Runner mode: **{s.get('runner_mode')}**",
            f"- Verdict: **{s.get('verdict')}**",
            f"- Next action: **{s.get('next_action')}**",
            f"- Candidate rows: **{s.get('candidate_rows')}**",
            f"- Pre-signal radar rows/candidate/cheap-before-signal: **{s.get('pre_signal_radar_rows')}/{s.get('pre_signal_radar_candidate_forming_rows')}/{s.get('pre_signal_radar_cheap_no_before_signal_rows')}**",
            f"- Pre-signal quote missing/not-cheap: **{s.get('pre_signal_radar_quote_missing_rows')}/{s.get('pre_signal_radar_no_not_cheap_now_rows')}**",
            f"- Pre-signal token/depth rows: **{s.get('pre_signal_radar_rows_with_no_token')}/{s.get('pre_signal_radar_rows_with_no_depth')}**",
            f"- Pre-signal statuses: `{s.get('pre_signal_radar_by_status')}`",
            f"- Pre-signal execution proof: `{s.get('pre_signal_radar_by_execution_proof')}`",
            f"- Pre-signal target snapshots: `{s.get('pre_signal_radar_target_snapshot_examples')}`",
            f"- Pre-signal reject reasons: `{s.get('pre_signal_radar_target_reject_reasons')}`",
            f"- Fast quote fresh/targetable/rows: **{s.get('fast_quote_radar_fresh_upper_no_rows')}/{s.get('fast_quote_radar_targetable_upper_no_rows')}/{s.get('fast_quote_radar_rows')}**",
            f"- Fast quote cheap/missing/not-cheap: **{s.get('fast_quote_radar_cheap_no_rows')}/{s.get('fast_quote_radar_quote_missing_rows')}/{s.get('fast_quote_radar_no_not_cheap_now_rows')}**",
            f"- Fast quote token/depth rows: **{s.get('fast_quote_radar_rows_with_no_token')}/{s.get('fast_quote_radar_rows_with_no_depth')}**",
            f"- Fast quote target sources: `{s.get('fast_quote_radar_by_target_source')}`",
            f"- Fast quote expensive-seed probes: **{s.get('fast_quote_radar_expensive_seed_probe_rows')}**",
            f"- Fast quote missing-seed probes: **{s.get('fast_quote_radar_missing_seed_probe_rows')}**",
            f"- Fast quote repriced with book / near-bucket: **{s.get('fast_quote_radar_repriced_with_book_rows')}/{s.get('fast_quote_radar_near_bucket_repriced_with_book_rows')}**",
            f"- Fast quote repriced timing: `{s.get('fast_quote_radar_repriced_with_book_by_timing')}`",
            f"- Fast quote repriced signal states: `{s.get('fast_quote_radar_repriced_with_book_by_signal_status')}`",
            f"- Fast quote near-bucket repriced examples: `{s.get('fast_quote_radar_near_bucket_repriced_examples')}`",
            f"- Fast quote target snapshots: `{s.get('fast_quote_radar_target_snapshot_examples')}`",
            f"- Fast quote reject reasons: `{s.get('fast_quote_radar_target_reject_reasons')}`",
            f"- Fast quote reject examples: `{s.get('fast_quote_radar_target_reject_examples')}`",
            f"- Quote capture rows: **{s.get('quote_capture_rows')}**",
            f"- Expensive seed rows: **{s.get('expensive_seed_rows')}**",
            f"- Expensive seed causes: `{s.get('expensive_seed_by_cause')}`",
            f"- Late reprice rows: **{s.get('late_reprice_rows')}**",
            f"- Late reprice lanes: `{s.get('late_reprice_by_lane')}`",
            f"- Early focus primary rows/groups: **{s.get('early_focus_primary_rows')}** / `{s.get('early_focus_primary_groups')}`",
            f"- Early focus watch plan: `{s.get('early_focus_group_watch_plan')}`",
            f"- Early focus next action: **{s.get('early_focus_next_action')}**",
            f"- Quote liquidity snapshots / rows with NO depth: **{s.get('quote_capture_liquidity_snapshot_rows')}/{s.get('quote_capture_rows_with_no_depth')}**",
            f"- Blocked would-win rows: **{s.get('blocked_would_win_rows')}**",
            f"- Pending truth rows: **{s.get('pending_truth_rows')}**",
            f"- Early watch rows: **{s.get('early_watch_rows')}**",
            f"- Raw after-fact watch rows: **{s.get('raw_after_fact_watch_rows')}**",
            f"- Pre-cancelled reprice focus rows: **{s.get('pre_cancelled_reprice_focus_rows')}**",
            f"- Pre-cancelled reprice timing: `{s.get('pre_cancelled_reprice_focus_by_timing')}`",
            f"- Pre-cancelled reprice signal states: `{s.get('pre_cancelled_reprice_focus_by_signal_status')}`",
            f"- Pre-cancelled reprice examples: `{s.get('pre_cancelled_reprice_focus_examples')}`",
            f"- Pre-cancelled reprice window plan: `{s.get('pre_cancelled_reprice_focus_window_plan')}`",
            f"- Early watch total output rows: **{s.get('early_watch_total_output_rows')}**",
            f"- Pre-signal closeout rows closed/pending: **{s.get('pre_signal_closeout_rows')} {s.get('pre_signal_closeout_closed_rows')}/{s.get('pre_signal_closeout_pending_truth_rows')}**",
            f"- Pre-signal closeout wins/losses/PnL: **{s.get('pre_signal_closeout_wins')}/{s.get('pre_signal_closeout_losses')}/{s.get('pre_signal_closeout_pnl_usd')}**",
            f"- Pre-signal closeout stage rows to 10/25/40: **{s.get('pre_signal_closeout_sample_stage')} {s.get('pre_signal_closeout_rows_to_10')}/{s.get('pre_signal_closeout_rows_to_25')}/{s.get('pre_signal_closeout_rows_to_40')}**",
            f"- Pre-signal closeout token/depth/proof complete: **{s.get('pre_signal_closeout_rows_with_no_token')}/{s.get('pre_signal_closeout_rows_with_no_depth')}/{s.get('pre_signal_closeout_complete_execution_proof_rows')}**",
            f"- Raw watch closeout closed/pending: **{s.get('raw_watch_closed_rows')}/{s.get('raw_watch_pending_truth_rows')}**",
            f"- Raw watch wins/losses/PnL: **{s.get('raw_watch_wins')}/{s.get('raw_watch_losses')}/{s.get('raw_watch_pnl_usd')}**",
            f"- Cheap-after-cancel rows: **{s.get('cheap_after_cancel_rows')}**",
            f"- Cheap-after-cancel patterns: `{s.get('cheap_after_cancel_by_pattern')}`",
            f"- Cheap-after-cancel top ICAOs: `{s.get('cheap_after_cancel_top_icaos')}`",
            f"- Cheap-after-cancel examples: `{s.get('cheap_after_cancel_examples')}`",
            f"- Cheap-after-cancel next action: **{s.get('cheap_after_cancel_next_action')}**",
            f"- Realistic fill proven/wait/unproven-win: **{s.get('realistic_fill_proven_rows')}/{s.get('realistic_fill_wait_truth_rows')}/{s.get('realistic_fill_unproven_win_rows')}**",
            f"- Realistic fill evidence: `{s.get('realistic_fill_by_evidence_status')}`",
            f"- Realistic fill repair lanes: `{s.get('realistic_fill_unproven_win_repair_lanes')}`",
            f"- Realistic fill historical no-book / active full-book capture: **{s.get('realistic_fill_historical_no_book_unrecoverable_rows')}/{s.get('realistic_fill_active_capture_full_book_rows')}**",
            f"- Realistic fill historical no-depth / active depth capture: **{s.get('realistic_fill_historical_no_depth_unrecoverable_rows')}/{s.get('realistic_fill_active_capture_no_depth_rows')}**",
            f"- Realistic fill historical reprice / active pre-reprice capture: **{s.get('realistic_fill_historical_repriced_unrecoverable_rows')}/{s.get('realistic_fill_active_capture_before_reprice_rows')}**",
            f"- Realistic fill historical thin depth / active thin depth: **{s.get('realistic_fill_historical_thin_depth_unrecoverable_rows')}/{s.get('realistic_fill_active_thin_depth_rows')}**",
            f"- Capture timing early/late-or-after-fact: **{s.get('capture_timing_early_visible_rows')}/{s.get('capture_timing_late_or_after_fact_rows')}**",
            f"- Capture timing signal-state blocked: **{s.get('capture_timing_signal_state_blocked_rows')}**",
            f"- Capture timing loop trigger/skipped-load: **{s.get('capture_timing_loop_trigger_runs')}/{s.get('capture_timing_loop_skipped_high_load')}**",
            f"- Capture timing trigger done/lock-busy/failed: **{s.get('capture_timing_trigger_status_done')}/{s.get('capture_timing_trigger_status_lock_busy_skip')}/{s.get('capture_timing_trigger_status_failed')}**",
            f"- Capture timing latest session trigger/skipped-load: **{s.get('capture_timing_latest_session_trigger_runs')}/{s.get('capture_timing_latest_session_skipped_high_load')}**",
            f"- Capture timing latest session interval/max-load: **{s.get('capture_timing_latest_session_interval_seconds')}s/{s.get('capture_timing_latest_session_max_load_1m')}**",
            f"- Capture timing latest trigger start/done/duration/in-progress: **{s.get('capture_timing_latest_trigger_started_at_utc')}/{s.get('capture_timing_latest_trigger_done_at_utc')}/{s.get('capture_timing_latest_trigger_duration_seconds')}s/{s.get('capture_timing_latest_trigger_in_progress')}**",
            f"- Capture timing latest completed trigger start/done/duration: **{s.get('capture_timing_latest_completed_trigger_started_at_utc')}/{s.get('capture_timing_latest_completed_trigger_done_at_utc')}/{s.get('capture_timing_latest_completed_trigger_duration_seconds')}s**",
            f"- Capture timing next action: **{s.get('capture_timing_next_action')}**",
            f"- Preopen readiness guard/real-run/dry-run: **{s.get('preopen_readiness_launch_guard_status')}/{s.get('preopen_readiness_real_run_allowed_now')}/{s.get('preopen_readiness_dry_run_allowed_now')}**",
            f"- Preopen readiness start/window Kyiv: **{s.get('preopen_readiness_recommended_start_at_kyiv')} / {s.get('preopen_readiness_target_window_start_at_kyiv')} - {s.get('preopen_readiness_target_window_end_at_kyiv')}**",
            f"- Preopen readiness focus rows/top/min NO: **{s.get('preopen_readiness_focus_rows')} / {s.get('preopen_readiness_focus_top_icaos')} / {s.get('preopen_readiness_focus_min_live_no_price')}**",
            f"- Preopen readiness next action: **{s.get('preopen_readiness_next_action')}**",
            f"- Execution ready/not ready: **{s.get('execution_ready_rows')}/{s.get('execution_not_ready_rows')}**",
            f"- Execution active blocker / historical-only not-ready rows: **{s.get('execution_active_blocker_rows')}/{s.get('execution_historical_only_not_ready_rows')}**",
            f"- Execution active repair queue: `{s.get('execution_active_repair_queue')}`",
            f"- Execution active repair examples: `{s.get('execution_active_repair_examples')}`",
            f"- Execution historical unrecoverable / active full-book missing: **{s.get('execution_historical_book_snapshot_unrecoverable_rows')}/{s.get('execution_active_missing_full_book_rows')}**",
            f"- Execution historical depth unrecoverable / active depth missing: **{s.get('execution_historical_orderbook_depth_unrecoverable_rows')}/{s.get('execution_active_missing_no_depth_rows')}**",
            f"- Execution historical worse ask / active worse ask: **{s.get('execution_historical_live_no_ask_worse_than_entry_rows')}/{s.get('execution_active_live_no_ask_worse_than_entry_rows')}**",
            f"- Execution historical thin depth / active thin depth: **{s.get('execution_historical_thin_orderbook_depth_unrecoverable_rows')}/{s.get('execution_active_thin_no_depth_rows')}**",
            f"- Execution historical after-fact / active after-fact: **{s.get('execution_historical_after_fact_timing_not_live_eligible_rows')}/{s.get('execution_active_after_fact_timing_not_live_eligible_rows')}**",
            f"- Execution historical cancelled / active cancelled: **{s.get('execution_historical_cancelled_signal_not_live_eligible_rows')}/{s.get('execution_active_cancelled_signal_not_live_eligible_rows')}**",
            f"- Execution blockers: `{s.get('top_execution_blockers')}`",
            f"- Deal passport journal rows/appended/main-ready: **{s.get('deal_passport_journal_rows')}/{s.get('deal_passport_journal_appended_rows')}/{s.get('deal_passport_journal_main_ready_rows')}**",
            f"- Deal passport journal complete/missing: **{s.get('deal_passport_journal_complete_entry_rows')} / `{s.get('deal_passport_journal_missing_entry_fields')}`**",
            f"- Deal passports main-ready/research-only: **{s.get('deal_passport_main_ready_rows')}/{s.get('deal_passport_research_only_rows')}**",
            f"- Deal passports complete/incomplete entry: **{s.get('deal_passport_complete_entry_rows')}/{s.get('deal_passport_incomplete_entry_rows')}**",
            f"- Deal passport research reasons: `{s.get('deal_passport_research_only_reasons')}`",
            f"- Deal passport missing fields: `{s.get('deal_passport_missing_entry_fields')}`",
            f"- Bucket-hold passport target/passport/complete/main-ready: **{s.get('bucket_hold_passport_target_rows')}/{s.get('bucket_hold_passport_rows')}/{s.get('bucket_hold_complete_entry_rows')}/{s.get('bucket_hold_main_ready_rows')}**",
            f"- Bucket-hold rows to 10/20 complete: **{s.get('bucket_hold_rows_to_10_complete_entry')}/{s.get('bucket_hold_rows_to_20_complete_entry')}**",
            f"- Bucket-hold rows to 10/20 main-ready: **{s.get('bucket_hold_rows_to_10_main_ready')}/{s.get('bucket_hold_rows_to_20_main_ready')}**",
            f"- Bucket-hold trusted PnL: **{s.get('bucket_hold_trusted_pnl_usd')}**",
            f"- Bucket-hold missing fields: `{s.get('bucket_hold_missing_entry_fields')}`",
            f"- Cancelled-signal audit rows book/depth: **{s.get('cancelled_signal_audit_rows')} {s.get('cancelled_signal_audit_book_rows')}/{s.get('cancelled_signal_audit_depth_rows')}**",
            f"- Cancelled-signal cheap/book after cancel: **{s.get('cancelled_signal_audit_cheap_or_book_after_cancel_rows')}**",
            f"- Cancelled-signal reasons: `{s.get('cancelled_signal_audit_by_reason')}`",
            f"- Cancelled-signal window plan: `{s.get('cancelled_signal_audit_window_plan')}`",
            f"- Priority fix: **{s.get('priority_fix')}**",
            f"- Upstream refresh boards: `{s.get('upstream_refresh_boards')}`",
            f"- Boards executed: `{s.get('boards_executed')}`",
            "",
        ]
    )


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_daytime_runner(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    board_runners: list[tuple[str, BoardRunner]] | None = None,
    runner_mode: str | None = None,
) -> dict[str, Any]:
    mode = runner_mode or os.getenv("POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE") or DEFAULT_RUNNER_MODE
    payload = build_payload(board_runners=board_runners, runner_mode=mode)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only weather market-inertia daytime boards.")
    parser.add_argument(
        "--mode",
        choices=[DEFAULT_RUNNER_MODE, "fast_quote"],
        default=os.getenv("POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE") or DEFAULT_RUNNER_MODE,
        help="full runs every board; fast_quote runs only the lightweight quote-capture proof path.",
    )
    args = parser.parse_args()
    payload = run_weather_market_inertia_daytime_runner(runner_mode=args.mode)
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_daytime_runner "
        f"verdict={s.get('verdict')} "
        f"candidates={s.get('candidate_rows')} "
        f"early_watch={s.get('early_watch_rows')} "
        f"priority_fix={s.get('priority_fix')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
