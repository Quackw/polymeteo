from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row


def test_strict_row_normalizes_source_preference_review_ready_telegram_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["source_runtime_resolution_class"] == "source_preference_review_ready"
    assert row["telegram_blockers_raw"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    ]
    assert row["telegram_blockers"] == [
        "source_preference_review_ready",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    ]


def test_strict_row_keeps_hard_source_repair_even_when_resolution_is_review_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "hard_source_background_repair",
                "resolution_class": "source_preference_review_ready",
                "source_hard_repair_required": True,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_runtime_resolution_class"] == "source_preference_review_ready"
    assert row["telegram_blockers_raw"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "fragile_weather_context",
    ]
    assert row["telegram_blockers"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "fragile_weather_context",
    ]
