from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_parallel_hardening_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def diagnostic_row(**overrides: object) -> dict:
    row = {
        "lane": "soft_supported",
        "pending_reason": "open_day",
        "icao": "CYYZ",
        "local_date": "2026-06-08",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 19,
        "paper_outcome": "paper_pending_truth",
        "paper_pnl_usd": None,
    }
    row.update(overrides)
    return row


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "local_date": "2026-06-01",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 19,
        "paper_outcome": "paper_win",
        "paper_pnl_usd": 1.0,
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    diagnostic_rows: list[dict],
    paper_rows: list[dict] | None = None,
    p2_rows: list[dict] | None = None,
    tg_rows: list[dict] | None = None,
    freshness_summary: dict | None = None,
    soft_summary: dict | None = None,
    quality_rows: list[dict] | None = None,
    source_quality_rows: list[dict] | None = None,
    strict_flow_repairs: list[dict] | None = None,
    strict_signal_rows: list[dict] | None = None,
) -> dict:
    diagnostic = tmp_path / "diagnostic.json"
    paper = tmp_path / "paper.json"
    p2 = tmp_path / "p2.json"
    tg = tmp_path / "tg.json"
    strict = tmp_path / "strict.json"
    freshness = tmp_path / "freshness.json"
    soft = tmp_path / "soft.json"
    money = tmp_path / "money.json"
    quality = tmp_path / "quality.json"
    source_quality = tmp_path / "source_quality.json"
    historical = tmp_path / "historical.json"
    coverage = tmp_path / "coverage.json"

    write_json(
        diagnostic,
        {
            "summary": {
                "strict_supported_rows": sum(1 for row in diagnostic_rows if row.get("lane") == "strict_supported"),
                "soft_supported_rows": sum(1 for row in diagnostic_rows if row.get("lane") == "soft_supported"),
                "strict_closed_rows": 0,
                "soft_closed_rows": 0,
            },
            "rows": diagnostic_rows,
        },
    )
    write_json(paper, {"rows": paper_rows or []})
    write_json(p2, {"rows": p2_rows or []})
    write_json(tg, {"rows": tg_rows or []})
    write_json(
        strict,
        {
            "summary": {"strict_flow_repair_worklist": strict_flow_repairs or []},
            "rows": strict_signal_rows or [],
        },
    )
    write_json(freshness, {"summary": freshness_summary or {"status": "fresh", "severity": "OK", "queue_age_sec": 2}})
    write_json(soft, {"summary": soft_summary or {"soft_support_verdict": "wait_more_soft_support_closes"}})
    write_json(money, {"summary": {"money_candidate_strategies": ["pre_peak_stall_upper_NO", "confirmed_bucket_lag"]}})
    write_json(quality, {"rows": quality_rows or []})
    write_json(source_quality, {"rows": source_quality_rows or []})
    write_json(
        historical,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "prior_verdict": "station_directional_context",
                    "source_scope": "station_season",
                    "sample_n": 42,
                    "primary_bucket_rate": 0.12,
                    "neighbor_bucket_rate": 0.24,
                    "directional_bias": "history_tends_below_primary",
                }
            ]
        },
    )
    write_json(coverage, {"rows": [{"icao": "CYYZ", "coverage_status": "station_prior_strong"}]})

    return board.build_payload(
        closeout_diagnostic_json=diagnostic,
        paper_json=paper,
        p2_json=p2,
        tg_blocker_json=tg,
        strict_signal_json=strict,
        freshness_json=freshness,
        soft_control_json=soft,
        money_lane_json=money,
        quality_json=quality,
        source_quality_execution_json=source_quality,
        historical_prior_json=historical,
        historical_coverage_json=coverage,
        generated_at_utc="2026-06-08T08:00:00+00:00",
    )


def test_soft_row_waits_for_closeout_before_promotion_review(tmp_path: Path) -> None:
    payload = build(tmp_path, diagnostic_rows=[diagnostic_row()])

    soft_rows = [row for row in payload["rows"] if row["workstream"] == "soft_to_strict_review_rule"]
    assert soft_rows[0]["decision"] == "wait_for_closeout_before_promotion_review"
    assert soft_rows[0]["promotion_target"] == "strict_review_only"
    assert payload["summary"]["soft_rules_by_decision"]["wait_for_closeout_before_promotion_review"] == 1


def test_positive_soft_close_with_prior_becomes_strict_review_candidate_only(tmp_path: Path) -> None:
    history = [paper_row(icao="CYYZ", paper_outcome="paper_win", paper_pnl_usd=1.0) for _ in range(3)]
    payload = build(
        tmp_path,
        diagnostic_rows=[
            diagnostic_row(pending_reason="closed_scored", paper_outcome="paper_win", paper_pnl_usd=1.0)
        ],
        paper_rows=history,
    )

    soft_rows = [row for row in payload["rows"] if row["workstream"] == "soft_to_strict_review_rule"]
    assert soft_rows[0]["decision"] == "strict_review_candidate_after_closeout"
    assert soft_rows[0]["promotion_target"] == "strict_review_only"


def test_hard_reason_keeps_soft_shadow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[
            diagnostic_row(pending_reason="blocked_by_policy", pending_detail="shadow_only_strategy:printed_bucket_market_lag_v2")
        ],
    )

    soft_rows = [row for row in payload["rows"] if row["workstream"] == "soft_to_strict_review_rule"]
    assert soft_rows[0]["decision"] == "keep_soft_or_blocked_shadow"
    assert "shadow_only_strategy" in soft_rows[0]["next_action"]


def test_p2_tg_and_freshness_are_actionable_workstreams(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        p2_rows=[
            {
                "icao": "LLBG",
                "lead_gap": "runner_up_too_close",
                "gaps": ["runner_up_too_close"],
                "operator_repair_track": "candidate_selection",
                "gap_board_next_action": "tighten_primary_vs_runner_weather_separation",
                "next_action": "tighten_primary_vs_runner_weather_separation",
                "closure_criterion": "primary vs runner separation is wide enough",
                "candidate_selection_repair_class": "primary_vs_runner_candidate_mismatch",
                "candidate_selection_repair_action": "tighten_primary_vs_runner_weather_separation",
                "candidate_selection_closure_criterion": "runner separation is wide enough or review-only",
                "candidate_selection_decision_basis": "strict review waits until candidate selection is resolved",
                "station_prior_verdict": "station_directional_context",
                "station_source_scope": "station_season",
                "station_sample_n": 274,
                "station_primary_bucket_rate": 0.0839,
                "station_neighbor_bucket_rate": 0.2409,
            }
        ],
        tg_rows=[
            {
                "icao": "LLBG",
                "row_state": "review_only",
                "strategy": "pre_peak_stall_upper_NO",
                "primary_next_action": "repair upstream strategy/core confirmation before Telegram",
                "telegram_unblock_criterion": "strategy_core_gate becomes strategy_core_ready",
            }
        ],
        freshness_summary={
            "status": "stale",
            "severity": "P1",
            "queue_age_sec": 1200,
            "next_action": "confirm runner is still cycling and queue report refreshes",
        },
        quality_rows=[
            {
                "icao": "KMIA",
                "priority": "P0",
                "domain": "brain_gap_repair",
                "issue": "truth_miss:wrong_bucket",
                "next_action": "validate_source_advisory_against_next_truth",
                "operator_decision_basis": "top quality queue item",
            }
        ],
        source_quality_rows=[
            {
                "icao": "FACT",
                "priority": "P2",
                "row_scope": "runtime_repair_execution",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "action": "monitor_clean_samples",
                "action_detail": "collect required clean samples before money review",
                "next_action": "wait for next clean-sample window at 2026-06-17T01:15:36+00:00; then refresh source runtime progress",
                "closure_criterion": "collect 6 clean samples for this lane; current clean streak is 4",
                "operator_decision_basis": "clean_samples=4/6",
                "consecutive_pass": 4,
                "required_clean_samples": 6,
                "sample_counted": False,
                "duplicate_sample_suppressed": True,
                "sample_window_state": "waiting_next_sample_window",
                "last_counted_at_utc": "2026-06-17T01:00:36+00:00",
                "next_sample_eligible_at_utc": "2026-06-17T01:15:36+00:00",
            }
        ],
        strict_flow_repairs=[
            {
                "affected_icaos": ["ZUCK"],
                "gap": "strategy_above_candidate_quote_missing_current",
                "meaning": "missing quote coverage for selected strategy-above-runner bucket",
                "next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                "priority": "P1",
                "repair_class": "active_effective_flow:strategy_above_candidate_quote_missing_current",
                "rows": 1,
            }
        ],
    )

    decisions = {row["workstream"]: row["decision"] for row in payload["rows"]}
    assert decisions["evidence_freshness"] == "repair_freshness_before_closeout_judgment"
    assert decisions["source_runtime_sampling"] == "collect_source_clean_samples"
    assert decisions["strict_effective_flow_frontier"] == "repair_strict_effective_flow_before_promotion"
    assert decisions["quality_operator_focus"] == "repair_quality_focus_before_promotion"
    assert decisions["p2_money_repair"] == "repair_before_promotion"
    assert decisions["telegram_review_blocker"] == "keep_review_or_blocked"
    assert payload["summary"]["freshness_severity"] == "P1"
    assert payload["summary"]["quality_focus_rows"] == 1
    assert payload["summary"]["quality_focus_icaos"] == ["KMIA"]
    assert payload["summary"]["quality_focus_by_priority"] == {"P0": 1}
    assert payload["summary"]["quality_focus_by_domain"] == {"brain_gap_repair": 1}
    assert payload["summary"]["source_runtime_sampling_rows"] == 1
    assert payload["summary"]["source_runtime_sampling_icaos"] == ["FACT"]
    assert payload["summary"]["source_runtime_sampling_by_decision"] == {"collect_source_clean_samples": 1}
    assert payload["summary"]["strict_frontier_rows"] == 1
    assert payload["summary"]["strict_frontier_icaos"] == ["ZUCK"]
    assert payload["summary"]["strict_frontier_repair_classes"] == {
        "active_effective_flow:strategy_above_candidate_quote_missing_current": 1
    }
    assert payload["summary"]["source_runtime_blocking_rows"] == 0
    assert payload["summary"]["immediate_next_actions"][1].startswith(
        "repair strict effective-flow frontier: active_effective_flow:strategy_above_candidate_quote_missing_current @ ZUCK"
    )
    assert payload["summary"]["immediate_next_actions"][2].startswith(
        "continue source runtime sampling: FACT (4/6 clean)"
    )
    assert "wait for next clean-sample window" in payload["summary"]["immediate_next_actions"][2]
    assert "2026-06-17T01:15:36+00:00" in payload["summary"]["immediate_next_actions"][2]
    assert "next eligible 2026-06-17T01:15:36+00:00" not in payload["summary"]["immediate_next_actions"][2]
    assert payload["summary"]["immediate_next_actions"][3].startswith(
        "repair top quality focus: P0 brain_gap_repair KMIA"
    )
    assert payload["summary"]["immediate_next_actions"][4] == (
        "repair top P2 money gap: LLBG runner_up_too_close - tighten_primary_vs_runner_weather_separation"
    )
    assert payload["summary"]["top_actions"] == payload["summary"]["immediate_next_actions"]
    assert payload["summary"]["p2_by_gap"]["runner_up_too_close"] == 1
    assert payload["summary"]["p2_by_operator_repair_track"] == {"candidate_selection": 1}
    assert payload["summary"]["candidate_selection_repair_rows"] == 1
    assert payload["summary"]["candidate_selection_repair_icaos"] == ["LLBG"]
    assert payload["summary"]["candidate_selection_repair_classes"] == {
        "primary_vs_runner_candidate_mismatch": 1
    }
    assert payload["summary"]["candidate_selection_repair_actions"] == {
        "tighten_primary_vs_runner_weather_separation": 1
    }
    assert payload["summary"]["telegram_by_state"]["review_only"] == 1
    p2_row = next(row for row in payload["rows"] if row["workstream"] == "p2_money_repair")
    assert p2_row["candidate_selection_repair_class"] == "primary_vs_runner_candidate_mismatch"
    assert p2_row["candidate_selection_repair_action"] == "tighten_primary_vs_runner_weather_separation"
    assert p2_row["operator_repair_track"] == "candidate_selection"
    assert p2_row["gap_board_next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert "review-only" in p2_row["candidate_selection_closure_criterion"]
    assert "candidate selection" in p2_row["candidate_selection_decision_basis"]
    assert p2_row["station_prior_verdict"] == "station_directional_context"
    assert p2_row["station_neighbor_bucket_rate"] == 0.2409
    source_row = next(row for row in payload["rows"] if row["workstream"] == "source_runtime_sampling")
    assert source_row["source_quality_consecutive_pass"] == 4
    assert source_row["source_quality_required_clean_samples"] == 6
    assert source_row["source_quality_sample_window_state"] == "waiting_next_sample_window"
    assert source_row["source_quality_next_sample_eligible_at_utc"] == "2026-06-17T01:15:36+00:00"
    assert source_row["closure_criterion"].startswith("collect 6 clean samples")
    strict_row = next(row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier")
    assert strict_row["repair_class"] == "active_effective_flow:strategy_above_candidate_quote_missing_current"
    assert strict_row["affected_icaos"] == ["ZUCK"]
    assert strict_row["next_action"] == "restore quote coverage for selected strategy-above-runner bucket before strict review"


def test_quality_focus_keeps_global_rows_behind_concrete_icao_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        quality_rows=[
            {
                "icao": "ALL",
                "priority": "P1",
                "domain": "probability_overconfidence",
                "issue": "strong_overconfidence_repair:probability_bin:60-69",
                "next_action": "recalibrate broad probability bin after concrete city repairs",
                "operator_decision_basis": "global calibration evidence",
            },
            {
                "icao": "RPLL",
                "priority": "P1",
                "domain": "brain_gap_repair",
                "issue": "truth_wait:source_advisory_watch",
                "next_action": "wait for closed truth row, then validate_source_advisory_against_next_truth",
                "operator_decision_basis": "city repair evidence",
            },
            {
                "icao": "CYYZ",
                "priority": "P1",
                "domain": "forecast_calibration",
                "issue": "city_probability_calibration",
                "next_action": "repair city probability calibration",
                "operator_decision_basis": "city calibration evidence",
            },
        ],
    )

    assert payload["summary"]["quality_focus_icaos"] == ["CYYZ", "RPLL", "ALL"]
    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert [row["icao"] for row in quality_rows] == ["CYYZ", "RPLL", "ALL"]


def test_quality_focus_waiting_for_truth_is_worded_as_wait_not_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        quality_rows=[
            {
                "icao": "ZHHH",
                "priority": "P1",
                "domain": "brain_gap_repair",
                "issue": "pending_truth;runner_up_too_close;surface_too_broad",
                "next_action": "wait for closed truth row, then tighten_primary_vs_runner_weather_separation",
                "operator_decision_basis": (
                    "brain_gap_repair; gaps=pending_truth,runner_up_too_close;"
                    " truth_wait=closed truth required before active repair"
                ),
            }
        ],
    )

    quality_row = next(row for row in payload["rows"] if row["workstream"] == "quality_operator_focus")
    assert quality_row["decision"] == "wait_for_quality_evidence_before_repair"
    assert quality_row["quality_wait"] is True
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "wait on quality focus: P1 brain_gap_repair ZHHH"
    )


def test_current_probability_context_quality_focus_is_review_not_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        quality_rows=[
            {
                "icao": "FACT",
                "priority": "P1",
                "domain": "current_probability_context",
                "issue": (
                    "probability_bin=30-39;strategy_core_not_ready;"
                    "core_market_not_confirming_strategy;current_probability_surface_refreshed"
                ),
                "next_action": (
                    "current-day Herbie/model probability surface is refreshed, but market already prices richer "
                    "than core; keep TG strict and require stronger core-vs-market confirmation before any promotion"
                ),
                "operator_decision_basis": (
                    "current_probability_context; market_verdict=market_richer_than_core; "
                    "keep TG/live strict until core-vs-market and weather trust confirm promotion"
                ),
            }
        ],
    )

    quality_row = next(row for row in payload["rows"] if row["workstream"] == "quality_operator_focus")
    assert quality_row["decision"] == "review_quality_focus_before_promotion"
    assert quality_row["quality_review"] is True
    assert quality_row["quality_wait"] is False
    assert payload["summary"]["operational_phase"] == "review_quality_focus"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "review quality focus: P1 current_probability_context FACT"
    )


def test_parallel_hardening_rebuilds_canonical_source_quality_payload(
    tmp_path: Path,
    monkeypatch,
) -> None:
    canonical_source_quality = tmp_path / "source_quality.json"
    write_json(
        canonical_source_quality,
        {
            "rows": [
                {
                    "icao": "STALE",
                    "row_scope": "runtime_repair_execution",
                    "repair_status": "collecting_clean_samples",
                    "action": "monitor_clean_samples",
                    "next_action": "stale source quality file should not drive parallel focus",
                }
            ]
        },
    )
    monkeypatch.setattr(board, "SOURCE_QUALITY_EXECUTION_JSON", canonical_source_quality)
    monkeypatch.setattr(
        board,
        "build_source_quality_execution_payload",
        lambda generated_at_utc=None: {
            "rows": [
                {
                    "icao": "KBKF",
                    "row_scope": "runtime_repair_execution",
                    "repair_status": "collecting_clean_samples",
                    "action": "monitor_clean_samples",
                    "next_action": "wait for next clean-sample window at 2026-06-17T02:31:43+00:00; then refresh source runtime progress",
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                    "sample_window_state": "counted_current_sample",
                    "next_sample_eligible_at_utc": "2026-06-17T02:31:43+00:00",
                }
            ]
        },
    )

    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[],
    )

    source_row = next(row for row in payload["rows"] if row["workstream"] == "source_runtime_sampling")
    assert source_row["icao"] == "KBKF"
    assert source_row["source_quality_consecutive_pass"] == 2
    assert source_row["source_quality_required_clean_samples"] == 6
    assert source_row["source_quality_sample_window_state"] == "counted_current_sample"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "continue source runtime sampling: KBKF (2/6 clean)"
    )
    assert "STALE" not in payload["summary"]["immediate_next_actions"][0]


def test_parallel_hardening_rebuilds_canonical_p2_repair_payload(
    tmp_path: Path,
    monkeypatch,
) -> None:
    canonical_p2 = tmp_path / "p2.json"
    write_json(
        canonical_p2,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "lead_gap": "runner_up_too_close",
                    "next_action": "stale P2 action should not drive parallel focus",
                }
            ]
        },
    )
    monkeypatch.setattr(board, "P2_JSON", canonical_p2)
    monkeypatch.setattr(
        board,
        "build_p2_money_repair_payload",
        lambda generated_at_utc=None: {
            "rows": [
                {
                    "icao": "RCSS",
                    "lead_gap": "runner_up_too_close",
                    "operator_repair_track": "gap_board",
                    "next_action": "tighten_primary_vs_runner_weather_separation",
                    "closure_criterion": "primary vs runner separation is wide enough",
                }
            ]
        },
    )

    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        p2_rows=[],
    )

    assert payload["summary"]["p2_rows"] == 1
    assert payload["summary"]["p2_by_gap"] == {"runner_up_too_close": 1}
    assert payload["summary"]["immediate_next_actions"][0] == (
        "repair top P2 money gap: RCSS runner_up_too_close - tighten_primary_vs_runner_weather_separation"
    )
    assert "ZUCK" not in payload["summary"]["immediate_next_actions"][0]


def test_source_watch_followups_are_prioritized_before_strict_frontier(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[
            {
                "icao": "KBKF",
                "priority": "P2",
                "row_scope": "source_drilldown_watch_followup",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "action": "monitor_source_replay_queue",
                "action_detail": "keep collecting clean samples until required threshold",
                "next_action": "keep collecting clean samples until required threshold",
                "closure_criterion": "source drilldown follow-up no longer appears in the priority queue",
                "operator_decision_basis": "repair_queue=taf_vs_observed_reconcile; immediate_operator_state=repair_review_ready",
                "immediate_operator_state": "repair_review_ready",
                "replay_current_status": "truth_usable_hit",
                "replay_operator_state": "repair_replay_miss",
                "replay_evidence_state": "replay_has_recent_miss",
                "sample_blockers": ["taf_conflict", "source_context_replay"],
                "source_flags": "taf_conflict",
            }
        ],
        strict_flow_repairs=[
            {
                "affected_icaos": ["ZUCK"],
                "gap": "strategy_above_candidate_quote_missing_current",
                "meaning": "missing quote coverage for selected strategy bucket",
                "next_action": "restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review",
                "priority": "P1",
                "repair_class": "active_effective_flow:strategy_above_candidate_quote_missing_current",
                "rows": 1,
            }
        ],
    )

    followup = next(row for row in payload["rows"] if row["workstream"] == "source_watch_followup_tail")
    assert followup["icao"] == "KBKF"
    assert followup["decision"] == "review_source_replay_tail_before_paper_quality"
    assert followup["source_quality_replay_operator_state"] == "repair_replay_miss"
    assert payload["summary"]["source_watch_followup_rows"] == 1
    assert payload["summary"]["source_watch_followup_icaos"] == ["KBKF"]
    assert payload["summary"]["source_watch_followup_by_decision"] == {
        "review_source_replay_tail_before_paper_quality": 1
    }
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "resolve source watch follow-up tail: KBKF"
    )
    assert payload["summary"]["immediate_next_actions"][1].startswith(
        "repair strict effective-flow frontier: active_effective_flow:strategy_above_candidate_quote_missing_current @ ZUCK"
    )


def test_timing_masked_strict_frontier_is_worded_as_wait_not_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        strict_flow_repairs=[
            {
                "affected_icaos": ["EDDM"],
                "gap": "strategy_above_candidate_quote_missing_after_window",
                "meaning": "timing-masked until next entry window",
                "next_action": "wait for the next entry window, then restore quote coverage",
                "priority": "P2",
                "repair_class": "timing_masked_watch:strategy_above_candidate_quote_missing_after_window",
                "rows": 12,
            }
        ],
    )

    strict_row = next(row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier")
    assert strict_row["decision"] == "wait_for_entry_window_before_strict_repair"
    assert strict_row["timing_masked"] is True
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "wait on strict effective-flow frontier: timing_masked_watch:strategy_above_candidate_quote_missing_after_window @ EDDM"
    )


def test_timing_masked_strict_frontier_falls_back_to_row_bucket_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        strict_flow_repairs=[
            {
                "affected_icaos": ["EFHK"],
                "gap": "strategy_above_candidate_quote_missing_after_window",
                "meaning": "timing-masked until next entry window",
                "next_action": "wait for the next entry window, then restore quote coverage",
                "priority": "P2",
                "repair_class": "timing_masked_watch:strategy_above_candidate_quote_missing_after_window",
                "rows": 1,
            }
        ],
        strict_signal_rows=[
            {
                "icao": "EFHK",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 20,
                "price_context_candidate_bucket": 17,
                "price_context_primary_bucket": 16,
                "price_context_candidate_bucket_link_status": "strategy_above_candidate",
                "price_context_candidate_bucket_source": "runner_next",
                "price_context_market_status": "candidate_not_quoted",
                "price_context_missing_quote_bucket": 20,
                "price_context_quoted_candidate_bucket": 17,
                "price_context_quote_gap_type": "strategy_bucket_quote_missing_candidate_bucket_quoted",
                "timing_masked_repair_class": "timing_masked_watch:strategy_above_candidate_quote_missing_after_window",
            }
        ],
    )

    strict_row = next(row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier")
    assert strict_row["bucket_contexts"][0]["bucket_path"] == "20->17"
    assert strict_row["bucket_contexts"][0]["bucket_delta"] == -3
    assert strict_row["bucket_contexts"][0]["missing_quote_bucket"] == 20
    assert strict_row["bucket_summary"] == "bucket 20->17, delta -3"
    assert "(bucket 20->17, delta -3)" in payload["summary"]["immediate_next_actions"][0]


def test_source_watch_followup_waiting_tail_is_worded_as_wait_not_resolve(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[
            {
                "icao": "LEMD",
                "priority": "P2",
                "row_scope": "source_drilldown_watch_followup",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "action": "restore_taf_context_or_bypass",
                "next_action": "wait for current truth and next valid local entry window",
                "immediate_operator_state": "wait_current_truth_and_timing",
            }
        ],
    )

    assert payload["summary"]["source_watch_followup_rows"] == 1
    assert payload["summary"]["operational_phase"] == "wait_source_watch_followup_tail"
    assert "waiting for current truth/timing" in payload["summary"]["operator_checkpoint"]
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "wait on source watch follow-up tail: LEMD"
    )


def test_passive_source_watch_followup_does_not_mask_strict_frontier(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[
            {
                "icao": "MMMX",
                "priority": "P2",
                "row_scope": "source_drilldown_watch_followup",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "action": "review_source_preference",
                "next_action": "no replay action required for current source row",
                "immediate_operator_state": "wait_for_timing_window",
            }
        ],
        strict_flow_repairs=[
            {
                "affected_icaos": ["EPWA"],
                "gap": "candidate_bucket_mismatch_current",
                "meaning": "current candidate bucket and paper strategy bucket do not align",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "priority": "P1",
                "repair_class": "active_effective_flow:candidate_bucket_mismatch_current",
                "rows": 1,
            }
        ],
    )

    assert payload["summary"]["source_watch_followup_rows"] == 1
    assert payload["summary"]["operational_phase"] == "repair_strict_effective_flow_frontier"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair strict effective-flow frontier: active_effective_flow:candidate_bucket_mismatch_current @ EPWA"
    )
    assert payload["summary"]["immediate_next_actions"][1].startswith(
        "wait on source watch follow-up tail: MMMX"
    )


def test_operational_phase_moves_to_quality_when_source_and_frontier_are_clean(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "KMIA",
                "priority": "P0",
                "domain": "brain_gap_repair",
                "issue": "truth_miss:wrong_bucket;weather_variables_disagree_with_heating",
                "next_action": "repair_weather_variable_weighting_or_heating_path",
                "operator_decision_basis": "weather metrics disagree with heating path",
            }
        ],
    )

    assert payload["summary"]["operational_phase"] == "repair_top_quality_focus"
    assert payload["summary"]["operator_checkpoint"] == (
        "top quality focus is the next paper/brain repair item before promotion review"
    )
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair top quality focus: P0 brain_gap_repair KMIA"
    )


def test_repair_ready_quality_focus_sorts_before_wait_only_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "KHOU",
                "priority": "P0",
                "domain": "brain_gap_repair",
                "issue": "truth_miss:wrong_bucket",
                "next_action": "wait for closed truth row, then validate_source_advisory_against_next_truth",
                "operator_decision_basis": "truth_wait=True",
                "truth_wait": True,
            },
            {
                "icao": "LIMC",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
        ],
    )

    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert quality_rows[0]["icao"] == "LIMC"
    assert quality_rows[0]["decision"] == "repair_quality_focus_before_promotion"
    assert quality_rows[1]["icao"] == "KHOU"
    assert quality_rows[1]["decision"] == "wait_for_quality_evidence_before_repair"
    assert payload["summary"]["operational_phase"] == "repair_top_quality_focus"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair top quality focus: P1 go_no_go_watch LIMC"
    )


def test_current_go_no_go_quality_focus_sorts_before_shadow_calibration(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "CYYZ",
                "priority": "P1",
                "domain": "forecast_calibration",
                "issue": "systematic_underforecast; quality=needs_penalty_or_review",
                "next_action": "apply as shadow confidence-cap candidate; validate by city/regime before any decision influence",
                "operator_decision_basis": "shadow confidence-cap evidence",
            },
            {
                "icao": "LIMC",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "candidate_selection_repair_class": "candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
        ],
    )

    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert quality_rows[0]["icao"] == "LIMC"
    assert quality_rows[0]["candidate_selection_repair_class"] == "candidate_bucket_mismatch_current"
    assert quality_rows[1]["icao"] == "CYYZ"
    assert payload["summary"]["candidate_selection_repair_rows"] == 1
    assert payload["summary"]["candidate_selection_repair_icaos"] == ["LIMC"]
    assert payload["summary"]["candidate_selection_repair_classes"] == {"candidate_bucket_mismatch_current": 1}
    assert payload["summary"]["candidate_selection_repair_actions"] == {
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review": 1
    }
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair top quality focus: P1 go_no_go_watch LIMC"
    )


def test_shadow_calibration_quality_focus_is_not_worded_as_active_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "CYYZ",
                "priority": "P1",
                "domain": "forecast_calibration",
                "issue": "systematic_underforecast; quality=needs_penalty_or_review",
                "next_action": "apply as shadow confidence-cap candidate; validate by city/regime before any decision influence",
                "operator_decision_basis": "shadow confidence-cap evidence",
            }
        ],
    )

    quality_row = next(row for row in payload["rows"] if row["workstream"] == "quality_operator_focus")
    assert quality_row["quality_shadow"] is True
    assert quality_row["decision"] == "repair_quality_focus_before_promotion"
    assert payload["summary"]["operational_phase"] == "review_shadow_quality_calibration"
    assert "shadow calibration evidence" in payload["summary"]["operator_checkpoint"]
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "review shadow quality focus: P1 forecast_calibration CYYZ"
    )


def test_passive_source_sampling_does_not_block_strict_frontier_phase(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[
            {
                "icao": "EDDM",
                "priority": "P2",
                "row_scope": "runtime_repair_execution",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "action": "monitor_clean_samples",
                "sample_blockers": [],
                "next_action": "wait for next clean-sample window at 2026-06-17T06:42:51+00:00; then refresh source runtime progress",
                "consecutive_pass": 4,
                "required_clean_samples": 6,
                "clean_samples_remaining": 2,
            }
        ],
        strict_flow_repairs=[
            {
                "affected_icaos": ["LTFM"],
                "bucket_contexts": [
                    {
                        "icao": "LTFM",
                        "strategy_bucket": 22,
                        "candidate_bucket": 29,
                        "bucket_path": "22->29",
                        "bucket_delta": 7,
                    }
                ],
                "gap": "bucket_alignment",
                "meaning": "strategy bucket and current candidate bucket diverge",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "priority": "P1",
                "repair_class": "active_effective_flow:bucket_alignment",
                "rows": 1,
            }
        ],
    )

    assert payload["summary"]["source_runtime_sampling_rows"] == 1
    assert payload["summary"]["source_runtime_blocking_rows"] == 0
    assert payload["summary"]["operational_phase"] == "repair_strict_effective_flow_frontier"
    assert payload["summary"]["operator_checkpoint"] == (
        "current strict effective-flow blocker must be repaired before strict paper candidates can appear"
    )
    strict_rows = [row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier"]
    assert strict_rows[0]["bucket_summary"] == "bucket 22->29, delta 7"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair strict effective-flow frontier: active_effective_flow:bucket_alignment @ LTFM (bucket 22->29, delta 7)"
    )
    assert payload["summary"]["immediate_next_actions"][1].startswith(
        "continue source runtime sampling: EDDM (4/6 clean)"
    )


def test_soft_money_lane_closeout_frontier_is_wait_phase(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        strict_flow_repairs=[
            {
                "affected_icaos": ["LEMD"],
                "bucket_contexts": [
                    {
                        "icao": "LEMD",
                        "strategy_bucket": 35,
                        "candidate_bucket": 35,
                        "bucket_path": "35->35",
                        "bucket_delta": 0,
                    }
                ],
                "gap": "soft_money_lane_wait_closeout",
                "meaning": "soft supported row is pending closeout before strict-review promotion",
                "next_action": "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion",
                "priority": "P1",
                "repair_class": "timing_window_no_strict_candidate:soft_money_lane_wait_closeout",
                "rows": 1,
            }
        ],
    )

    assert payload["summary"]["operational_phase"] == "wait_soft_money_lane_closeout"
    assert payload["summary"]["operator_checkpoint"] == (
        "soft-supported money-lane row is pending closeout; keep paper-only until closed evidence reaches promotion thresholds"
    )
    strict_rows = [row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier"]
    assert strict_rows[0]["decision"] == "wait_for_soft_money_lane_closeout"
    assert strict_rows[0]["bucket_summary"] is None
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "wait on strict/soft closeout frontier: timing_window_no_strict_candidate:soft_money_lane_wait_closeout @ LEMD"
    )
    assert "bucket 35->35" not in payload["summary"]["immediate_next_actions"][0]


def test_replay_prior_is_context_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row(lane="strict_supported")],
        paper_rows=[paper_row(icao="EFHK", strategy_bucket=20), paper_row(icao="LFPB", strategy_bucket=20)],
    )

    replay_rows = [row for row in payload["rows"] if row["workstream"] == "historical_replay_prior"]
    assert replay_rows[0]["decision"] == "use_as_context_only"
    assert replay_rows[0]["prior_verdict"] == "thin_prior_watch_only"
    assert replay_rows[0]["station_prior_context"] == "station_prior_available"
    assert replay_rows[0]["station_prior_verdict"] == "station_directional_context"
    assert replay_rows[0]["station_sample_n"] == 42
    assert payload["summary"]["replay_rows"] == 1
    assert payload["summary"]["replay_by_station_context"]["station_prior_available"] == 1
