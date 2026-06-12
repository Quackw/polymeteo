from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_go_no_go_control_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(
    *,
    icao: str = "KMIA",
    strategy: str = "pre_peak_stall_upper_NO",
    permission: str = "paper_sim_weather_supported",
    outcome: str = "paper_pending_truth",
    pnl: float | None = None,
) -> dict:
    return {
        "icao": icao,
        "strategy": strategy,
        "paper_permission": permission,
        "paper_outcome": outcome,
        "paper_pnl_usd": pnl,
    }


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    gap_summary: dict | None = None,
    temp_summary: dict | None = None,
    truth_summary: dict | None = None,
    attribution_summary: dict | None = None,
    curated_summary: dict | None = None,
    wide_summary: dict | None = None,
    money_lane_summary: dict | None = None,
    strict_signal_summary: dict | None = None,
    strict_signal_rows: list[dict] | None = None,
    soft_support_summary: dict | None = None,
    closeout_summary: dict | None = None,
    source_summary: dict | None = None,
    source_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    source = tmp_path / "source.json"
    city_timing = tmp_path / "city_timing.json"
    truth = tmp_path / "truth.json"
    attribution = tmp_path / "attribution.json"
    curated = tmp_path / "curated.json"
    wide = tmp_path / "wide.json"
    money_lane = tmp_path / "money_lane.json"
    strict_signal = tmp_path / "strict_signal.json"
    soft_support = tmp_path / "soft_support.json"
    closeout = tmp_path / "closeout.json"

    write_json(paper, {"summary": {}, "rows": paper_rows})
    write_json(gap, {"summary": gap_summary or {"p0_icaos": [], "p1_icaos": []}, "rows": []})
    write_json(temp, {"summary": temp_summary or {"source_blocked_icaos": []}, "rows": []})
    write_json(source, {"summary": source_summary or {}, "rows": source_rows or []})
    write_json(city_timing, {"summary": {}, "rows": city_timing_rows or []})
    write_json(truth, {"summary": truth_summary or {"quality": "waiting_for_truth", "scored_snapshots": 0, "usable_hit_rate": None}, "rows": []})
    write_json(attribution, {"summary": attribution_summary or {"paper_pnl_usd": -2000.0}, "rows": []})
    write_json(curated, {"summary": curated_summary or {"paper_pnl_usd": 700.0}, "rows": []})
    write_json(wide, {"summary": wide_summary or {"paper_pnl_usd": -2500.0}, "rows": []})
    write_json(
        money_lane,
        {
            "summary": money_lane_summary
            or {"money_candidate_strategies": ["pre_peak_stall_upper_NO", "confirmed_bucket_lag"]},
            "rows": [],
        },
    )
    write_json(strict_signal, {"summary": strict_signal_summary or {}, "rows": strict_signal_rows or []})
    write_json(soft_support, {"summary": soft_support_summary or {}, "rows": []})
    write_json(closeout, {"summary": closeout_summary or {}, "rows": []})

    return board.build_payload(
        paper_json=paper,
        gap_json=gap,
        temp_json=temp,
        source_drilldown_json=source,
        city_timing_json=city_timing,
        truth_json=truth,
        attribution_json=attribution,
        curated_json=curated,
        wide_json=wide,
        money_lane_json=money_lane,
        strict_signal_json=strict_signal,
        soft_support_json=soft_support,
        closeout_diagnostic_json=closeout,
        generated_at_utc="2026-06-07T08:30:00+00:00",
    )


def test_go_no_go_waits_for_more_supported_closes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", outcome="paper_pending_truth"),
            paper_row(icao="RKPK", outcome="paper_pending_truth"),
            paper_row(icao="RKSI", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_supported_closes"
    assert summary["go_no_go_verdict"] == "wait_more_supported_closes"
    assert summary["supported_closed_rows"] == 0
    assert summary["supported_pending_truth_rows"] == 3


def test_go_no_go_distinguishes_empty_money_lane_from_waiting_closeout(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", strategy="yes_ladder_hot", outcome="paper_win", pnl=1.0),
            paper_row(icao="RKPK", strategy="yes_ladder_hot", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_supported_rows"
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["supported_rows"] == 0
    assert summary["supported_closed_rows"] == 0
    assert summary["research_supported_rows"] == 2
    assert "first money-lane supported paper row" in summary["next_action"]


def test_go_no_go_explains_research_supported_closed_rows_outside_money_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="RKSI", strategy="post_peak_upper_NO", outcome="paper_win", pnl=249.0),
        ],
        money_lane_summary={"money_candidate_strategies": ["pre_peak_stall_upper_NO", "confirmed_bucket_lag"]},
        closeout_summary={"supported_closed_rows": 1, "strict_closed_rows": 1, "soft_closed_rows": 0},
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["supported_rows"] == 0
    assert summary["supported_closed_rows"] == 0
    assert summary["supported_rows_all"] == 1
    assert summary["supported_closed_rows_all"] == 1
    assert summary["research_supported_rows"] == 1
    assert summary["research_supported_closed_rows"] == 1
    assert summary["research_supported_closed_strategy_counts"] == {"post_peak_upper_NO": 1}
    assert summary["money_lane_excluded_supported_closed_rows"] == 1
    assert summary["money_lane_excluded_strategies"] == ["post_peak_upper_NO"]
    assert "money_lane_strategies" in summary["supported_counter_scope"]
    assert summary["counter_reconciliation_status"] == "closeout_exists_outside_money_lane_counter"
    assert summary["counter_reconciliation"]["money_lane_supported_closed_rows"] == 0
    assert summary["counter_reconciliation"]["all_supported_closed_rows"] == 1
    assert summary["counter_reconciliation"]["closeout_diagnostic_supported_closed_rows"] == 1
    assert summary["research_supported_closed_details"] == [
        {
            "icao": "RKSI",
            "city": None,
            "local_date": None,
            "strategy": "post_peak_upper_NO",
            "side": None,
            "strategy_bucket": None,
            "paper_outcome": "paper_win",
            "paper_pnl_usd": 249.0,
            "paper_win": None,
            "truth_bucket": None,
            "scope_reason": "strategy_not_in_money_lane",
        }
    ]


def test_go_no_go_explains_empty_strict_lane_waiting_review_thresholds(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="EFHK", strategy="pre_peak_stall_upper_NO", permission="paper_sim_weather_supported_soft", outcome="paper_win", pnl=2.4),
            paper_row(icao="CYYZ", strategy="pre_peak_stall_upper_NO", permission="paper_sim_weather_supported_soft", outcome="paper_pending_truth"),
        ],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "strict_review_backlog_rows": 2,
            "strict_review_backlog_closed_rows": 1,
            "strict_review_backlog_pending_rows": 1,
            "strict_review_backlog_pnl_usd": 2.4,
            "strict_review_backlog_win_rate": 1.0,
            "strict_review_backlog_icaos": ["CYYZ", "EFHK"],
            "strict_review_backlog_class_decisions": {
                "soft_money_lane_evidence_wait_10_25_40": {
                    "closed_rows": 1,
                    "pending_rows": 1,
                    "wins": 1,
                    "losses": 0,
                    "pnl_usd": 2.4,
                    "win_rate": 1.0,
                    "decision": "bootstrap_positive_collect_to_10",
                    "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
                    "icaos": ["CYYZ", "EFHK"],
                }
            },
        },
        soft_support_summary={
            "soft_supported_rows": 5,
            "soft_supported_closed_rows": 1,
            "soft_supported_pending_truth_rows": 4,
            "soft_supported_pnl_usd": 2.4483,
            "soft_supported_win_rate": 1.0,
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
            "by_soft_class_decision": {"collect_more_before_class_judgment": 2},
            "soft_class_next_unlocks": [
                {
                    "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
                    "closed_rows": 1,
                    "rows_to_10": 9,
                    "rows_to_25": 24,
                    "rows_to_40": 39,
                    "decision": "collect_more_before_class_judgment",
                    "promotion_target": "strict_review_only",
                    "promotion_not_tg_live": True,
                }
            ],
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["strict_lane_empty_reason"] == "waiting_strict_review_closeout_thresholds"
    assert summary["strict_review_backlog_rows"] == 2
    assert summary["strict_review_backlog_closed_rows"] == 1
    assert summary["strict_review_backlog_pending_rows"] == 1
    assert summary["strict_review_next_unlocks"] == [
        {
            "class": "soft_money_lane_evidence_wait_10_25_40",
            "decision": "bootstrap_positive_collect_to_10",
            "closed_rows": 1,
            "pending_rows": 1,
            "wins": 1,
            "losses": 0,
            "pnl_usd": 2.4,
            "win_rate": 1.0,
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
            "icaos": ["CYYZ", "EFHK"],
        }
    ]
    assert summary["soft_supported_rows"] == 5
    assert summary["soft_supported_closed_rows"] == 1
    assert summary["soft_supported_pending_truth_rows"] == 4
    assert summary["soft_supported_pnl_usd"] == 2.4483
    assert summary["soft_supported_win_rate"] == 1.0
    assert summary["soft_rows_to_10"] == 9
    assert summary["soft_rows_to_25"] == 24
    assert summary["soft_rows_to_40"] == 39
    assert summary["soft_promotion_target"] == "strict_review_only"
    assert summary["soft_promotion_not_tg_live"] is True
    assert summary["soft_class_decisions"] == {"collect_more_before_class_judgment": 2}
    assert summary["soft_class_next_unlocks"] == [
        {
            "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "closed_rows": 1,
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "decision": "collect_more_before_class_judgment",
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
        }
    ]


def test_go_no_go_reports_strict_effective_flow_timing_or_history_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"timing": 108, "historical_local_date": 51},
        },
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "local_date": "2026-06-09",
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "source",
            },
            {
                "icao": "CYYZ",
                "local_date": "2026-06-08",
                "effective_flow_blocker_class": "historical_local_date",
                "diagnostic_blocker_class": "brain",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_effective_flow_blocker_classes"] == {
        "historical_local_date": 51,
        "timing": 108,
    }
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["status"] == "pass"
    assert "wait for fresh local entry windows" in strict_flow_check["note"]


def test_go_no_go_reports_active_strict_effective_flow_repair_needed(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"brain": 2, "timing": 10},
        },
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-09",
                "strategy": "printed_bucket_market_lag",
                "side": "YES",
                "strategy_bucket": 20,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "sniper_window_watch",
                "city_timing_local_date": "2026-06-09",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {"brain": 2}
    assert summary["strict_active_effective_flow_icaos"] == ["CYYZ"]
    assert summary["strict_active_effective_flow_details"] == [
        {
            "icao": "CYYZ",
            "city": "Toronto",
            "local_date": "2026-06-09",
            "strategy": "printed_bucket_market_lag",
            "side": "YES",
            "strategy_bucket": 20,
            "paper_permission": "paper_blocked_by_weather_brain",
            "city_timing_status": "sniper_window_watch",
            "city_timing_local_date": "2026-06-09",
            "diagnostic_blocker_class": "brain",
            "effective_flow_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
            "weather_brain_gate": "strategy_contradicts_weather_brain",
            "source_diagnostic_class": "source_advisory_conflict",
        }
    ]
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["status"] == "track"
    assert "repair listed active effective flow blockers" in strict_flow_check["note"]


def test_go_no_go_ignores_non_actionable_strategy_without_bucket_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"non_actionable_strategy_without_bucket": 1},
        },
        strict_signal_rows=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "local_date": "2026-06-12",
                "strategy": "thermal_missing_identity",
                "side": "WAIT",
                "strategy_bucket": None,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "sniper_window_watch",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "non_actionable_strategy_without_bucket",
                "diagnostic_blocker_reason_group": "strategy_without_bucket",
                "weather_brain_gate": "strategy_without_bucket",
                "source_diagnostic_class": "source_status_missing",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_ignores_non_actionable_research_strategy_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "by_effective_flow_blocker_class": {"non_actionable_research_strategy": 1},
        },
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 20,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "non_actionable_research_strategy",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_passes_validation_window_with_positive_sample(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKSI", outcome="paper_win", pnl=1.0) for _ in range(2)]
    rows += [paper_row(icao="OPKC", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "validation_window"
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"
    assert summary["supported_closed_rows"] == 10
    assert summary["supported_pnl_usd"] == 6.0
    assert summary["supported_win_rate"] == 0.8


def test_go_no_go_fails_edge_window_when_city_concentration_is_too_high(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "edge_window"
    assert summary["go_no_go_verdict"] == "edge_fail_stop"
    assert summary["supported_closed_rows"] == 25
    assert summary["top_icao"] == "KMIA"
    assert summary["top_icao_share"] == 0.8


def test_go_no_go_holds_when_quality_repairs_are_active(tmp_path: Path) -> None:
    rows = [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(12)]
    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["LLBG"], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["LLBG"]},
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "hold_quality_repairs"
    assert summary["active_p0_icaos"] == ["LLBG"]
    assert summary["source_blocked_icaos"] == ["LLBG"]
    assert summary["active_quality_repair_icaos"] == ["LLBG"]


def test_go_no_go_deduplicates_p1_source_repair_by_icao(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["ZBAA"]},
        temp_summary={"source_blocked_icaos": ["ZBAA"]},
    )

    summary = payload["summary"]
    assert summary["active_p1_icaos"] == ["ZBAA"]
    assert summary["source_blocked_icaos"] == ["ZBAA"]
    assert summary["active_quality_repair_icaos"] == ["ZBAA"]
    assert summary["active_quality_repair_count"] == 1
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_holds_on_two_distinct_quality_repairs(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["ZBAA"]},
        temp_summary={"source_blocked_icaos": ["KBKF"]},
    )

    summary = payload["summary"]
    assert summary["active_quality_repair_icaos"] == ["KBKF", "ZBAA"]
    assert summary["active_quality_repair_count"] == 2
    assert summary["go_no_go_verdict"] == "hold_quality_repairs"


def test_go_no_go_keeps_timing_suppressed_p1_as_background_quality_repair(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["KBKF", "OEJN", "RPLL", "SBGR"]},
        city_timing_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-10",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "OEJN",
                "city": "Jeddah",
                "local_date": "2026-06-10",
                "timing_status": "preheat_watch_only",
                "recommended_action": "paper_watch_only_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "RPLL",
                "city": "Manila",
                "local_date": "2026-06-10",
                "timing_status": "late_watch_only",
                "recommended_action": "late_watch_only_no_tg",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-10",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["active_p1_icaos"] == []
    assert summary["timing_suppressed_p1_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["background_quality_repair_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"
    assert summary["timing_suppressed_p1_details"][0]["scope"] == "timing_suppressed_background_quality_repair"
    quality_check = [row for row in payload["rows"] if row["check"] == "quality_repairs_clear"][0]
    assert quality_check["current"]["timing_suppressed_p1"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert quality_check["status"] == "pass"


def test_go_no_go_uses_source_drilldown_hard_repairs_when_present(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]
    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["KBKF", "EGLC"]},
        source_summary={"hard_source_repair_icaos": ["EGLC"]},
        source_rows=[
            {
                "icao": "EGLC",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
                "source_replay_priority": "P1",
            },
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["source_drilldown_present"] is True
    assert summary["source_blocked_icaos"] == ["EGLC"]
    assert summary["legacy_source_blocked_icaos"] == ["EGLC", "KBKF"]
    assert summary["legacy_source_only_icaos"] == ["KBKF"]
    assert summary["legacy_source_block_policy_effect"] == "diagnostic_only_ignored_for_active_repairs_when_source_drilldown_present"
    assert summary["background_source_repair_icaos"] == []
    assert summary["source_replay_watch_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_icaos"] == ["EGLC"]
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_keeps_non_exposed_hard_source_repairs_as_background(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["EGLC", "ZBAA"]},
        source_summary={"hard_source_repair_icaos": ["EGLC", "ZBAA"], "active_lane_source_blocker_icaos": []},
        source_rows=[
            {
                "icao": "EGLC",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            },
            {
                "icao": "ZBAA",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["source_blocked_icaos"] == []
    assert summary["legacy_source_blocked_icaos"] == ["EGLC", "ZBAA"]
    assert summary["legacy_source_only_icaos"] == []
    assert summary["hard_source_repair_icaos"] == ["EGLC", "ZBAA"]
    assert summary["background_source_repair_icaos"] == ["EGLC", "ZBAA"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_source_gap_p1_to_replay_watch_when_drilldown_clears_hard_source(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]
    gap_rows = [
        {
            "icao": "KBKF",
            "brain_gaps": ["pending_truth", "taf_conflict_blocks_brain"],
        }
    ]
    paper = tmp_path / "paper.json"
    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    source = tmp_path / "source.json"
    city_timing = tmp_path / "city_timing.json"
    truth = tmp_path / "truth.json"
    attribution = tmp_path / "attribution.json"
    curated = tmp_path / "curated.json"
    wide = tmp_path / "wide.json"
    money_lane = tmp_path / "money_lane.json"
    write_json(paper, {"summary": {}, "rows": rows})
    write_json(gap, {"summary": {"p0_icaos": [], "p1_icaos": ["KBKF"]}, "rows": gap_rows})
    write_json(temp, {"summary": {"source_blocked_icaos": ["KBKF"]}, "rows": []})
    write_json(
        source,
        {
            "summary": {"hard_source_repair_icaos": []},
            "rows": [
                {
                    "icao": "KBKF",
                    "source_hard_repair_required": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_priority": "P2",
                }
            ],
        },
    )
    write_json(city_timing, {"summary": {}, "rows": []})
    write_json(truth, {"summary": {"quality": "waiting_for_truth", "scored_snapshots": 0, "usable_hit_rate": None}, "rows": []})
    write_json(attribution, {"summary": {"paper_pnl_usd": -2000.0}, "rows": []})
    write_json(curated, {"summary": {"paper_pnl_usd": 700.0}, "rows": []})
    write_json(wide, {"summary": {"paper_pnl_usd": -2500.0}, "rows": []})
    write_json(money_lane, {"summary": {"money_candidate_strategies": ["pre_peak_stall_upper_NO"]}, "rows": []})

    payload = board.build_payload(
        paper_json=paper,
        gap_json=gap,
        temp_json=temp,
        source_drilldown_json=source,
        city_timing_json=city_timing,
        truth_json=truth,
        attribution_json=attribution,
        curated_json=curated,
        wide_json=wide,
        money_lane_json=money_lane,
        generated_at_utc="2026-06-07T08:30:00+00:00",
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["KBKF"]
    assert summary["active_p1_icaos"] == []
    assert summary["legacy_source_only_icaos"] == ["KBKF"]
    assert summary["source_downgraded_from_p1_icaos"] == ["KBKF"]
    assert summary["source_replay_watch_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_counts_only_money_lane_rows_for_verdict(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", strategy="pre_peak_stall_upper_NO", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", strategy="confirmed_bucket_lag", outcome="paper_win", pnl=1.0) for _ in range(2)]
    rows += [paper_row(icao="RKSI", strategy="yes_ladder_hot", outcome="paper_win", pnl=1.0) for _ in range(8)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["supported_rows_all"] == 14
    assert summary["supported_closed_rows_all"] == 14
    assert summary["supported_closed_rows"] == 6
    assert summary["research_supported_rows"] == 8
    assert summary["research_supported_closed_rows"] == 8
    assert summary["go_no_go_verdict"] == "wait_more_supported_closes"
    assert summary["money_lane_strategies"] == ["confirmed_bucket_lag", "pre_peak_stall_upper_NO"]
