from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_soft_support_control_board_fixtures import build_payload as build
from weather_brain_soft_support_control_board_fixtures import paper_row


def test_soft_support_waits_for_more_closes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(outcome="paper_pending_truth", city="Toronto", local_date="2026-06-13", side="NO", strategy_bucket=28, paper_timing_label="too_early_preheat", preflip_bucket_link_status="candidate_aligned", brain_verdict="brain_late_context", current_brain_verdict="brain_late_context", current_source_trust="late_context_only", weather_brain_gate="runner_visible_but_brain_uncertain", entry_price=0.18),
            paper_row(icao="KBKF", outcome="paper_pending_truth", city="Denver", local_date="2026-06-13", side="NO", strategy_bucket=29, paper_timing_label="too_early_preheat", preflip_bucket_link_status="primary_fallback_aligned", brain_verdict="brain_blocked_source", current_brain_verdict="brain_blocked_source", current_source_trust="source_repair_required", weather_brain_gate="runner_visible_but_brain_uncertain", entry_price=0.21),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_soft_support_closes"
    assert summary["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 2
    assert summary["source_quarantined_soft_rows"] == 0
    assert summary["source_quarantined_soft_icaos"] == []
    assert summary["soft_supported_closed_rows"] == 0
    assert summary["soft_closed_rows"] == 0
    assert summary["soft_pending_truth_rows"] == 2
    assert summary["current_soft_open_rows"] == 2
    assert summary["current_soft_open_icaos"] == ["CYYZ", "KBKF"]
    assert summary["current_soft_open_by_class"] == {
        "watch_only_uncertain_gate:runner_visible_but_brain_uncertain": 2
    }
    assert summary["current_soft_open_by_timing"] == {"too_early_preheat": 2}
    assert summary["current_soft_open_by_source_trust"] == {
        "late_context_only": 1,
        "source_repair_required": 1,
    }
    assert summary["current_soft_open_by_brain_verdict"] == {
        "brain_blocked_source": 1,
        "brain_late_context": 1,
    }
    assert payload["stage"] == "collecting_soft_support_closes"
    assert payload["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert payload["soft_supported_rows"] == 2
    assert payload["soft_supported_closed_rows"] == 0
    assert payload["current_soft_open_rows"] == 2
    assert summary["current_soft_open_by_link_status"] == {
        "candidate_aligned": 1,
        "primary_fallback_aligned": 1,
    }
    assert summary["current_soft_open_details"] == payload["current_soft_open_details"]
    assert summary["soft_supported_pending_truth_details"] == payload["current_soft_open_details"]
    assert summary["soft_pnl_usd"] == 0
    assert summary["rows_to_10"] == 10
    assert summary["rows_to_25"] == 25
    assert summary["rows_to_40"] == 40
    assert summary["promotion_not_tg_live"] is True
    assert summary["by_soft_class_decision"] == {"collect_more_before_class_judgment": 1}
    assert summary["soft_class_next_unlocks"] == [
        {
            "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "closed_rows": 0,
            "rows_to_10": 10,
            "rows_to_25": 25,
            "rows_to_40": 40,
            "decision": "collect_more_before_class_judgment",
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
        }
    ]
    assert payload["current_soft_open_details"] == [
        {
            "icao": "KBKF",
            "city": "Denver",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 29,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_outcome": "paper_pending_truth",
            "paper_soft_reason": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "paper_timing_label": "too_early_preheat",
            "preflip_bucket_link_status": "primary_fallback_aligned",
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "brain_verdict": "brain_blocked_source",
            "current_brain_verdict": "brain_blocked_source",
            "current_source_trust": "source_repair_required",
            "entry_price": 0.21,
        },
        {
            "icao": "CYYZ",
            "city": "Toronto",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 28,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_outcome": "paper_pending_truth",
            "paper_soft_reason": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "paper_timing_label": "too_early_preheat",
            "preflip_bucket_link_status": "candidate_aligned",
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "brain_verdict": "brain_late_context",
            "current_brain_verdict": "brain_late_context",
            "current_source_trust": "late_context_only",
            "entry_price": 0.18,
        },
    ]


def test_soft_support_validation_window_can_look_promising(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(1)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_validation_window"
    assert summary["soft_support_verdict"] == "soft_lane_promising"
    assert summary["soft_supported_closed_rows"] == 10
    assert summary["soft_closed_rows"] == 10
    assert summary["soft_supported_pnl_usd"] == 6.0
    assert summary["soft_pnl_usd"] == 6.0
    assert summary["soft_supported_win_rate"] == 0.8
    assert summary["soft_win_rate"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 15
    assert summary["rows_to_40"] == 30


def test_soft_support_edge_window_can_fail_on_city_concentration(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_weak"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["top_icao"] == "CYYZ"
    assert summary["top_icao_share"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 15


def test_soft_support_edge_window_can_pass_but_still_waits_for_40(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(7)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(3)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_pass_so_far"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_40"] == 15
    assert "40-row strict-review gate" in summary["next_action"]


def test_soft_support_promotion_window_can_become_strict_review_candidate_only(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(5)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_promotion_window"
    assert summary["soft_support_verdict"] == "soft_lane_candidate_for_strict_review"
    assert summary["soft_supported_closed_rows"] == 40
    assert summary["top_icao_share"] == 0.5
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 0
    assert payload["soft_classes"][0]["decision"] == "strict_review_candidate_only"
    assert payload["soft_classes"][0]["promotion_target"] == "strict_review_only"
    assert payload["soft_classes"][0]["promotion_not_tg_live"] is True


def test_soft_support_quarantines_source_blocked_soft_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="CYYZ", outcome="paper_pending_truth"),
            paper_row(icao="EFHK", outcome="paper_win", pnl=2.4),
        ],
        source_summary={"hard_source_repair_icaos": ["CYYZ"]},
        source_rows=[
            {
                "icao": "CYYZ",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 1
    assert summary["source_quarantined_soft_rows"] == 1
    assert summary["source_quarantined_soft_icaos"] == ["CYYZ"]
    assert summary["soft_supported_closed_rows"] == 1
    assert summary["soft_supported_pending_truth_rows"] == 0
    assert summary["current_soft_open_rows"] == 0
    assert summary["current_soft_open_icaos"] == []
    assert summary["rows_to_10"] == 9
    assert payload["source_paths"]["source_drilldown_json"].endswith("source.json")


def test_soft_support_surfaces_decision_snapshot_mismatch_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="EPWA",
                outcome="paper_pending_truth",
                soft_reason="core_market_not_confirming_strategy_paper_soft",
                city="Warsaw",
                local_date="2026-06-13",
                side="NO",
                strategy_bucket=25,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
                decision_snapshot_mismatch=True,
                paper_timing_label="too_early_preheat",
            )
        ],
    )

    summary = payload["summary"]
    assert summary["decision_snapshot_mismatch_rows"] == 1
    assert summary["decision_snapshot_mismatch_icaos"] == ["EPWA"]
    mismatch_check = [row for row in payload["rows"] if row["check"] == "soft_decision_snapshot_mismatch"][0]
    assert mismatch_check["status"] == "track"
    assert mismatch_check["current"] == {"rows": 1, "icaos": ["EPWA"]}
    assert payload["decision_snapshot_mismatch_details"] == [
        {
            "icao": "EPWA",
            "city": "Warsaw",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 25,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_soft_reason": "core_market_not_confirming_strategy_paper_soft",
            "brain_verdict": "brain_late_context",
            "current_brain_verdict": "brain_uncertain",
            "current_source_trust": "low_or_watch_weather_trust",
            "paper_timing_label": "too_early_preheat",
            "weather_brain_gate": "strategy_contradicts_weather_brain",
        }
    ]
