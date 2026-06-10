from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "paper_permission": "paper_sim_weather_supported",
        "paper_outcome": "paper_pending_truth",
        "paper_win": None,
        "paper_pnl_usd": None,
        "diagnostic_blocker_class": "passed",
        "strategy": "confirmed_bucket_lag",
        "weather_brain_gate": "weather_brain_primary_aligned",
        "entry_price": 0.17,
        "entry_price_raw": 0.17,
        "entry_price_defaulted": False,
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-06-08",
        "side": "YES",
        "strategy_bucket": 16,
        "paper_timing_label": "entry_window",
        "diagnostic_blocker_subclass": "passed",
        "diagnostic_blocker_reason_group": "passed",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "NZWN",
        "local_date": "2026-06-08",
        "candidate_next_bucket": 16,
        "entry_timing_state": "entry_window",
        "market_comparison": {
            "candidate_market_yes_price": 0.17,
            "candidate_market_no_price": 0.83,
            "market_compare_status": "market_watching_candidate",
        },
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    rows: list[dict],
    source_rows: list[dict] | None = None,
    preflip_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
    city_timing_summary: dict | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    source = tmp_path / "source.json"
    preflip = tmp_path / "preflip.json"
    decision = tmp_path / "decision.json"
    city_timing = tmp_path / "city_timing.json"
    write_json(paper, {"rows": rows})
    if source_rows is not None:
        write_json(source, {"rows": source_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    if decision_rows is not None:
        write_json(decision, {"rows": decision_rows})
    if city_timing_rows is not None or city_timing_summary is not None:
        write_json(city_timing, {"rows": city_timing_rows or [], "summary": city_timing_summary or {}})
    return board.build_payload(
        paper_json=paper,
        source_conflict_json=source,
        pre_flip_json=preflip,
        decision_json=decision,
        city_timing_json=city_timing,
        generated_at_utc="2026-06-08T12:00:00+00:00",
    )


def test_wellington_like_strict_paper_row_becomes_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row()])

    summary = payload["summary"]
    row = payload["rows"][0]
    assert summary["strict_paper_signal_candidates"] == 1
    assert summary["telegram_auto_send_allowed_by_this_board"] is False
    assert row["strict_paper_signal_candidate"] is True
    assert row["telegram_policy"] == "operator_watch_only"
    assert row["blockers"] == []
    assert row["diagnostic_blocker_subclass"] == "passed"
    assert summary["by_diagnostic_blocker_class"] == {"passed": 1}
    assert summary["by_paper_permission"] == {"paper_sim_weather_supported": 1}
    assert summary["passed_rows"] == 1
    assert summary["passed_non_strict_rows"] == 0
    assert summary["by_diagnostic_blocker_subclass"] == {"passed": 1}
    assert summary["by_diagnostic_blocker_reason_group"] == {"passed": 1}


def test_soft_rows_do_not_become_strict_paper_tg_candidates(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(paper_permission="paper_sim_weather_supported_soft")])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert "not_strict_paper" in row["blockers"]
    assert payload["summary"]["passed_rows"] == 1
    assert payload["summary"]["passed_non_strict_rows"] == 1
    assert payload["summary"]["passed_non_strict_by_permission"] == {"paper_sim_weather_supported_soft": 1}
    assert payload["summary"]["passed_non_strict_by_blocker"] == {"not_strict_paper": 1}
    assert payload["summary"]["top_city_reason_groups"] == [
        {"key_1": "NZWN", "key_2": "passed", "rows": 1}
    ]
    assert row["strict_review_backlog_class"] == "soft_research_only"
    assert row["strict_review_backlog_candidate"] is False
    assert row["promotion_target"] == "none"
    assert payload["summary"]["strict_review_backlog_rows"] == 0
    assert payload["summary"]["promotion_target"] == "strict_review_only"


def test_soft_money_lane_no_is_strict_review_backlog_only_not_tg(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                entry_price=0.04,
                entry_price_raw=0.04,
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["strict_review_backlog_class"] == "soft_money_lane_evidence_wait_10_25_40"
    assert row["strict_review_backlog_candidate"] is True
    assert row["promotion_target"] == "strict_review_only"
    assert "never direct TG/live" in row["promotion_next_action"]
    assert payload["summary"]["strict_review_backlog_rows"] == 1
    assert payload["summary"]["strict_review_backlog_closed_rows"] == 0
    assert payload["summary"]["strict_review_backlog_pending_rows"] == 1
    assert payload["summary"]["strict_review_backlog_win_rate"] is None
    assert payload["summary"]["strict_review_backlog_pnl_usd"] == 0
    assert payload["summary"]["strict_review_backlog_icaos"] == ["NZWN"]
    assert payload["summary"]["strict_review_backlog_by_permission"] == {"paper_sim_weather_supported_soft": 1}


def test_trial_non_money_strategy_stays_research_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="yes_ladder_hot",
                side="YES",
                entry_price=0.02,
                entry_price_raw=0.02,
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_review_backlog_class"] == "trial_research_strategy_not_money_lane"
    assert row["strict_review_backlog_candidate"] is False
    assert row["promotion_target"] == "none"
    assert payload["summary"]["strict_review_backlog_rows"] == 0


def test_repair_class_helpers_preserve_timing_and_brain_shadow_splits() -> None:
    timing_row = {
        "strict_paper_signal_candidate": False,
        "local_date": "2026-06-09",
        "city_timing_local_date": "2026-06-09",
        "city_timing_tg_allowed": False,
        "city_timing_status": "post_close_block",
        "diagnostic_blocker_class": "brain",
        "price_context_diagnostic_class": "candidate_bucket_mismatch",
    }

    assert board.effective_flow_blocker_class(timing_row) == "timing"
    row = {**timing_row, "effective_flow_blocker_class": "timing"}
    assert board.price_context_repair_class(row) == "candidate_bucket_mismatch_late_or_historical"
    assert board.underlying_repair_class(row) == "brain_shadow_historical_or_timing"

    current_brain = {"diagnostic_blocker_class": "brain", "effective_flow_blocker_class": "brain"}
    assert board.underlying_repair_class(current_brain) == "brain_active_current_confirmation"


def test_source_repair_class_distinguishes_gate_relevant_from_shadow_advisory() -> None:
    gate_row = {
        "source_diagnostic_class": "source_advisory_conflict",
        "blockers": ["source_not_clean_for_strict_signal:source_advisory_conflict"],
        "effective_flow_blocker_class": "source",
    }
    shadow_row = {
        "source_diagnostic_class": "source_advisory_conflict",
        "blockers": [
            "source_not_clean_for_strict_signal:source_advisory_conflict",
            "late_timing_window",
        ],
        "effective_flow_blocker_class": "timing",
    }

    assert board.source_repair_class(gate_row) == "source_gate_relevant_conflict"
    assert board.source_repair_class(shadow_row) == "source_advisory_shadow"


def test_strict_review_backlog_reports_closed_quality_without_tg_promotion(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=3.5,
            ),
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="confirmed_bucket_lag",
                side="YES",
                paper_outcome="paper_loss",
                paper_win=False,
                paper_pnl_usd=-2.0,
                icao="UUWW",
            ),
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="yes_ladder_hot",
                side="YES",
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=9.0,
                icao="EDDM",
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["strict_paper_signal_candidates"] == 0
    assert summary["strict_review_backlog_rows"] == 2
    assert summary["strict_review_backlog_closed_rows"] == 2
    assert summary["strict_review_backlog_pending_rows"] == 0
    assert summary["strict_review_backlog_wins"] == 1
    assert summary["strict_review_backlog_losses"] == 1
    assert summary["strict_review_backlog_win_rate"] == 0.5
    assert summary["strict_review_backlog_pnl_usd"] == 1.5
    assert summary["strict_review_backlog_closed_by_class"] == {
        "soft_money_lane_evidence_wait_10_25_40": 1,
        "trial_money_lane_review_after_closeout": 1,
    }
    assert summary["strict_review_backlog_pnl_by_class"] == {
        "soft_money_lane_evidence_wait_10_25_40": 3.5,
        "trial_money_lane_review_after_closeout": -2.0,
    }
    assert summary["strict_review_backlog_class_decisions"] == {
        "soft_money_lane_evidence_wait_10_25_40": {
            "rows": 1,
            "closed_rows": 1,
            "pending_rows": 0,
            "wins": 1,
            "losses": 0,
            "win_rate": 1.0,
            "pnl_usd": 3.5,
            "decision": "bootstrap_positive_collect_to_10",
            "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
            "icaos": ["NZWN"],
        },
        "trial_money_lane_review_after_closeout": {
            "rows": 1,
            "closed_rows": 1,
            "pending_rows": 0,
            "wins": 0,
            "losses": 1,
            "win_rate": 0.0,
            "pnl_usd": -2.0,
            "decision": "negative_bootstrap_do_not_promote",
            "next_action": "keep out of TG/live and strict promotion; inspect loss rows before adding more flow",
            "icaos": ["UUWW"],
        },
    }
    assert summary["strict_review_backlog_loss_details"] == [
        {
            "icao": "UUWW",
            "city": "Wellington",
            "local_date": "2026-06-08",
            "strategy": "confirmed_bucket_lag",
            "side": "YES",
            "strategy_bucket": 16,
            "entry_price": 0.17,
            "paper_permission": "paper_trial_weather_supported",
            "paper_pnl_usd": -2.0,
            "strict_review_backlog_class": "trial_money_lane_review_after_closeout",
            "weather_brain_gate": "weather_brain_primary_aligned",
            "brain_verdict": None,
            "current_source_trust": None,
            "paper_timing_label": "entry_window",
        }
    ]
    trial_row = next(
        row for row in payload["rows"] if row["strict_review_backlog_class"] == "trial_money_lane_review_after_closeout"
    )
    assert trial_row["strict_review_backlog_class_decision"] == "negative_bootstrap_do_not_promote"
    assert "keep out of TG/live" in trial_row["strict_review_backlog_class_next_action"]


def test_runner_supported_gate_is_not_strict_tg_candidate_even_if_permission_drifted(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(weather_brain_gate="weather_brain_runner_supported")])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "gate_not_allowed_for_strict_signal" in row["blockers"]


def test_defaulted_price_blocks_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "gate_relevant:defaulted_price"
    assert row["price_required_for_strict_watch"] is True
    assert payload["summary"]["by_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["by_price_relevance_class"] == {"gate_relevant:defaulted_price": 1}
    assert payload["summary"]["by_required_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["price_default_bottleneck_status"] == "active_gate_relevant_price_blocks"
    assert payload["summary"]["price_default_operator_status"] == "active_strict_price_bottleneck"
    assert "repair quote linkage" in payload["summary"]["price_default_operator_interpretation"]
    assert payload["summary"]["price_default_diagnostic_actions"] == [
        {
            "context": "missing_preflip_snapshot_current",
            "rows": 1,
            "severity": "P2",
            "next_action": "restore current preflip snapshot coverage for this city/date",
        }
    ]
    assert payload["summary"]["price_defaulted_rows"] == 1
    assert payload["summary"]["price_defaulted_gate_relevant_rows"] == 1
    assert payload["summary"]["by_defaulted_price_context"] == {"missing_preflip_city_snapshot": 1}
    assert payload["summary"]["price_blocker_icaos"] == ["NZWN"]
    assert row["entry_price_effective"] == 0.5
    assert row["entry_price_raw"] is None
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"
    assert row["price_context_diagnostic_class"] == "missing_preflip_city_snapshot"


def test_unknown_timing_blocks_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_timing_label="unknown",
                diagnostic_blocker_subclass="timing_unknown:active",
                diagnostic_blocker_reason_group="timing_unknown:active",
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "timing_not_entry_window:unknown" in row["blockers"]
    assert row["diagnostic_blocker_subclass"] == "timing_unknown:active"
    assert payload["summary"]["by_diagnostic_blocker_subclass"] == {"timing_unknown:active": 1}
    assert payload["summary"]["by_diagnostic_blocker_reason_group"] == {"timing_unknown:active": 1}


def test_timing_allowed_city_without_strict_candidate_is_reported_as_gate_problem(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(paper_permission="paper_sim_weather_supported_soft")],
        preflip_rows=[preflip_row()],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={
            "by_timing_status": {"entry_window": 1},
            "currently_tg_timing_allowed_icaos": ["NZWN"],
            "post_close_block_icaos": [],
            "preheat_wait_icaos": [],
        },
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["city_timing_status"] == "entry_window"
    assert row["city_timing_tg_allowed"] is True
    assert summary["by_city_timing_status"] == {"entry_window": 1}
    assert summary["currently_tg_timing_allowed_icaos"] == ["NZWN"]
    assert summary["timing_operator_status"] == "entry_window_exists_but_no_strict_candidate"
    assert "do not weaken TG timing gate" in summary["timing_operator_next_action"]
    assert summary["timing_allowed_non_candidate_rows"] == 1
    assert summary["timing_allowed_non_candidate_by_permission"] == {"paper_sim_weather_supported_soft": 1}
    assert summary["timing_allowed_non_candidate_by_gate"] == {"weather_brain_primary_aligned": 1}
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {
        "paper_permission_not_strict": 1
    }
    assert summary["timing_allowed_non_candidate_by_factor"] == {"permission_not_strict": 1}
    assert summary["timing_allowed_non_candidate_details"] == [
        {
            "icao": "NZWN",
            "city": "Wellington",
            "strategy": "confirmed_bucket_lag",
            "side": "YES",
            "strategy_bucket": 16,
            "entry_price_raw": 0.17,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_timing_label": "entry_window",
            "diagnostic_blocker_class": "passed",
            "diagnostic_blocker_subclass": "passed",
            "weather_brain_gate": "weather_brain_primary_aligned",
            "brain_verdict": None,
            "current_brain_verdict": None,
            "current_source_trust": None,
            "source_diagnostic_class": "source_check_unavailable",
            "source_repair_class": "source_check_unavailable",
            "preflip_candidate_next_bucket": 16,
            "preflip_primary_bucket": None,
            "price_context_repair_class": "ok",
            "price_context_bucket_delta": 0,
            "price_context_primary_bucket_delta": None,
            "preflip_candidate_core_probability": None,
            "preflip_candidate_market_verdict": None,
            "preflip_candidate_market_yes_price": 0.17,
            "preflip_candidate_market_no_price": 0.83,
            "timing_allowed_failure_class": "paper_permission_not_strict",
            "timing_allowed_failure_factors": ["permission_not_strict"],
            "timing_allowed_next_repair": "collect paper closeout evidence before promotion; no TG/live promotion",
            "timing_allowed_core_repair_class": "collect_paper_evidence_before_promotion",
            "timing_allowed_core_confirmation_gap": "permission_not_strict",
            "timing_allowed_core_repair_next_action": "keep paper-only until closed evidence supports strict-review promotion",
            "underlying_repair_class": "passed",
            "strict_review_backlog_candidate": False,
            "promotion_next_action": "keep soft-only; class is not a clean money-lane NO evidence row",
            "blockers": ["not_strict_paper"],
        }
    ]
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "collect_paper_evidence_before_promotion": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {"permission_not_strict": 1}


def test_effective_flow_blocker_uses_city_timing_without_overwriting_raw_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EDDM",
                city="Munich",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
            paper_row(
                icao="CYYZ",
                city="Toronto",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        city_timing_rows=[
            {
                "icao": "EDDM",
                "timing_status": "post_close_block",
                "recommended_action": "late_watch_only_no_tg",
                "tg_timing_allowed": False,
            },
            {
                "icao": "CYYZ",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            },
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["CYYZ"]},
    )

    rows = {row["icao"]: row for row in payload["rows"]}
    assert rows["EDDM"]["diagnostic_blocker_class"] == "brain"
    assert rows["EDDM"]["effective_flow_blocker_class"] == "timing"
    assert rows["EDDM"]["underlying_repair_class"] == "brain_shadow_historical_or_timing"
    assert rows["CYYZ"]["diagnostic_blocker_class"] == "brain"
    assert rows["CYYZ"]["effective_flow_blocker_class"] == "brain"
    assert rows["CYYZ"]["underlying_repair_class"] == "brain_active_current_confirmation"
    assert payload["summary"]["by_diagnostic_blocker_class"] == {"brain": 2}
    assert payload["summary"]["by_underlying_repair_class"] == {
        "brain_active_current_confirmation": 1,
        "brain_shadow_historical_or_timing": 1,
    }
    assert payload["summary"]["by_effective_flow_blocker_class"] == {"brain": 1, "timing": 1}
    assert any(
        item["repair_class"] == "underlying_diagnostic:brain_active_current_confirmation"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_effective_flow_blocker_marks_stale_local_date_rows_as_historical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-08",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        city_timing_rows=[
            {
                "icao": "CYYZ",
                "local_time": "2026-06-09T12:46:58-04:00",
                "timing_status": "sniper_window_watch",
                "recommended_action": "local_window_open_need_core_confirmation",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["city_timing_local_date"] == "2026-06-09"
    assert row["effective_flow_blocker_class"] == "historical_local_date"
    assert row["underlying_repair_class"] == "brain_shadow_historical_or_timing"
    assert payload["summary"]["by_effective_flow_blocker_class"] == {"historical_local_date": 1}


def test_preheat_wait_is_waiting_condition_not_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        city_timing_summary={
            "by_timing_status": {"preheat_wait": 2},
            "currently_tg_timing_allowed_icaos": [],
            "preheat_wait_icaos": ["HKO", "NZWN"],
            "post_close_block_icaos": [],
        },
    )

    summary = payload["summary"]
    assert summary["strict_paper_signal_candidates"] == 0
    assert summary["timing_operator_status"] == "waiting_for_next_entry_windows"
    assert any(
        item["repair_class"] == "waiting_condition:preheat_wait"
        and item["priority"] == "INFO"
        and item["affected_icaos"] == ["HKO", "NZWN"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "timing:preheat_wait"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_timing_allowed_soft_money_lane_reports_closeout_and_core_low_factors(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                strategy_bucket=25,
                entry_price=0.715,
                entry_price_raw=0.715,
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=25,
                primary_bucket=24,
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.285,
                    "candidate_market_no_price": 0.715,
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={
            "by_timing_status": {"entry_window": 1},
            "currently_tg_timing_allowed_icaos": ["NZWN"],
        },
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["timing_allowed_failure_class"] == "soft_money_lane_wait_closeout"
    assert row["timing_allowed_core_repair_class"] == "core_probability_repair_needed"
    assert row["timing_allowed_core_confirmation_gap"] == "core_probability_low:0.243735"
    assert "core_vs_market probability surface" in row["timing_allowed_core_repair_next_action"]
    assert row["timing_allowed_failure_factors"] == [
        "brain:brain_uncertain",
        "core_probability_low",
        "gate:runner_visible_but_brain_uncertain",
        "market:core_probability_too_low",
        "no_price_not_cheap",
        "permission_not_strict",
    ]
    assert "10/25/40 closed rows" in row["timing_allowed_next_repair"]
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {
        "soft_money_lane_wait_closeout": 1
    }
    assert summary["timing_allowed_non_candidate_by_factor"]["core_probability_low"] == 1
    assert summary["timing_allowed_non_candidate_by_factor"]["no_price_not_cheap"] == 1
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "core_probability_repair_needed": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {
        "core_probability_low:0.243735": 1
    }


def test_timing_allowed_source_advisory_prioritizes_source_repair_before_core(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row()],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
        preflip_rows=[preflip_row()],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["timing_allowed_failure_class"] == "source_not_clean_for_strict"
    assert row["timing_allowed_core_repair_class"] == "repair_source_before_core_promotion"
    assert row["timing_allowed_core_confirmation_gap"] == "source:source_advisory_conflict"
    assert "before treating core probability" in row["timing_allowed_core_repair_next_action"]
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "repair_source_before_core_promotion": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {
        "source:source_advisory_conflict": 1
    }


def test_defaulted_price_with_no_candidate_bucket_explains_price_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "true_missing_candidate"
    assert row["price_context_entry_timing_state"] == "entry_window"
    assert row["price_context_market_status"] == "no_candidate_bucket"
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"true_missing_candidate": 1}
    assert payload["summary"]["by_required_price_context_repair_class"] == {"true_missing_candidate": 1}
    assert any(
        item["repair_class"] == "price_context:true_missing_candidate"
        and item["next_action"] == "repair candidate bucket generation; no candidate or primary fallback is available"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_missing_candidate_bucket_with_primary_bucket_is_linkage_not_plain_no_candidate(tmp_path: Path) -> None:
    aligned = build(
        tmp_path / "aligned",
        [
            paper_row(
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )
    aligned_row = aligned["rows"][0]
    assert aligned_row["price_context_diagnostic_class"] == "primary_fallback_aligned"
    assert aligned_row["price_context_repair_class"] == "primary_fallback_aligned"
    assert aligned_row["price_context_primary_bucket"] == 16
    assert aligned_row["price_context_primary_bucket_delta"] == 0
    assert aligned["summary"]["by_required_price_context_diagnostic_class"] == {
        "primary_fallback_aligned": 1
    }
    assert aligned["summary"]["by_required_price_context_repair_class"] == {
        "primary_fallback_aligned": 1
    }
    assert not any(
        item["repair_class"] == "price_context:no_candidate_bucket"
        for item in aligned["summary"]["strict_flow_repair_worklist"]
    )

    mismatched = build(
        tmp_path / "mismatched",
        [
            paper_row(
                strategy_bucket=18,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )
    mismatched_row = mismatched["rows"][0]
    assert mismatched_row["price_context_diagnostic_class"] == "primary_fallback_mismatch"
    assert mismatched_row["price_context_repair_class"] == "primary_fallback_mismatch_current"
    assert mismatched_row["price_context_primary_bucket_delta"] == -2


def test_primary_fallback_mismatch_late_rows_are_shadow_not_active_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=18,
                paper_timing_label="late_hold",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "primary_fallback_mismatch"
    assert row["price_context_repair_class"] == "primary_fallback_mismatch_late_or_historical"
    assert row["effective_flow_blocker_class"] == "timing"
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "primary_fallback_mismatch_late_or_historical": 1
    }


def test_missing_strategy_bucket_without_concrete_strategy_is_non_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_observation",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                paper_timing_label="late_hold",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="missing_strategy_bucket",
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "missing_strategy_bucket"
    assert row["price_context_repair_class"] == "strategy_bucket_absent_non_actionable"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "strategy_bucket_absent_non_actionable": 1
    }
    assert any(
        item["repair_class"] == "price_context:strategy_bucket_absent_non_actionable"
        and item["priority"] == "INFO"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_defaulted_price_with_different_candidate_bucket_explains_link_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[preflip_row(candidate_next_bucket=23)],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["price_context_candidate_bucket"] == 23
    assert row["price_context_bucket_delta"] == -4
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"candidate_bucket_mismatch": 1}
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "candidate_bucket_mismatch_current": 1
    }


def test_defaulted_price_with_strategy_above_runner_explains_current_link_status(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=23,
                primary_bucket=22,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=27,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate"
    assert row["price_context_repair_class"] == "strategy_above_candidate_current"
    assert row["price_context_candidate_bucket_source"] == "runner_next"
    assert row["price_context_candidate_bucket_link_status"] == "strategy_above_candidate"
    assert row["price_context_strategy_alignment_bucket"] == 27


def test_strategy_above_candidate_quote_missing_is_current_quote_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=62,
                primary_bucket=61,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=68,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["price_context_repair_class"] == "strategy_above_candidate_quote_missing_current"
    assert row["price_context_market_status"] == "candidate_not_quoted"
    assert row["preflip_candidate_market_yes_price"] is None
    assert row["preflip_candidate_market_no_price"] is None
    assert row["timing_allowed_failure_class"] == "strategy_above_candidate_quote_missing"
    assert row["timing_allowed_core_repair_class"] == "repair_strategy_bucket_quote_before_core_confirmation"
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:strategy_above_candidate_quote_missing"
        and item["priority"] == "P2"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_non_selected_strategy_bucket_is_not_current_bucket_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=66,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=62,
                primary_bucket=61,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=68,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["timing_allowed_failure_class"] == "strategy_not_selected_by_preflip_alignment"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "strategy_not_selected_by_preflip_alignment": 1
    }
    assert not any(
        item["repair_class"] == "timing_window_no_strict_candidate:candidate_bucket_mismatch"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:strategy_not_selected_by_preflip_alignment"
        and item["priority"] == "P3"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_directional_strategy_bucket_expected_is_not_primary_fallback_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=32,
                primary_bucket=27,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=32,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "directional_strategy_bucket_expected"
    assert row["price_context_repair_class"] == "directional_strategy_bucket_quote_missing_current"
    assert row["price_context_primary_bucket_delta"] == -5
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "directional_strategy_bucket_quote_missing_current": 1
    }


def test_directional_strategy_bucket_uses_linked_quote_confirmation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=32,
                primary_bucket=27,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=32,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.32,
                    "candidate_market_no_price": 0.68,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "directional_strategy_bucket_expected"
    assert row["price_context_repair_class"] == "directional_strategy_bucket_quote_confirmed_current"
    assert row["price_context_market_status"] == "market_watching_candidate"
    assert row["preflip_candidate_market_yes_price"] == 0.32
    assert row["preflip_candidate_market_no_price"] == 0.68


def test_missing_preflip_snapshot_without_concrete_strategy_is_non_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_missing_identity",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "missing_preflip_city_snapshot"
    assert row["price_context_repair_class"] == "missing_preflip_snapshot_non_actionable"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "missing_preflip_snapshot_non_actionable": 1
    }


def test_candidate_bucket_mismatch_late_rows_are_split_from_current_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="late_hold",
            )
        ],
        preflip_rows=[preflip_row(candidate_next_bucket=23)],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_late_or_historical"
    assert row["effective_flow_blocker_class"] == "timing"
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "candidate_bucket_mismatch_late_or_historical": 1
    }
    assert any(
        item["repair_class"] == "price_context:candidate_bucket_mismatch_late_or_historical"
        and "stale/late" in item["next_action"]
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_bucket_alignment_mismatch_is_not_reported_as_strict_price_bottleneck(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="strategy_contradicts_weather_brain",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
                diagnostic_blocker_subclass="bucket_alignment:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-08",
                candidate_next_bucket=77,
                market_comparison={
                    "candidate_market_yes_price": 0.0065,
                    "candidate_market_no_price": 0.9935,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["KLAX"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["strict_paper_signal_candidate"] is False
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "non_actionable:defaulted_price"
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["timing_allowed_failure_class"] == "candidate_bucket_mismatch"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"
    assert row["timing_allowed_core_confirmation_gap"] == "bucket_mismatch:paper=72:preflip=77"
    assert summary["by_diagnostic_blocker_class"] == {"bucket_alignment": 1}
    assert summary["price_default_bottleneck_status"] == "clear_non_actionable_defaults_only"
    assert summary["price_default_operator_status"] == "not_current_strict_bottleneck"
    assert summary["price_defaulted_gate_relevant_rows"] == 0
    assert summary["by_defaulted_price_context"] == {"candidate_bucket_mismatch": 1}
    assert summary["by_defaulted_price_repair_context"] == {"candidate_bucket_mismatch_current": 1}
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:candidate_bucket_mismatch"
        and item["affected_icaos"] == ["KLAX"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "underlying_diagnostic:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_defaulted_price_with_missing_market_quote_explains_quote_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=82,
                market_comparison={
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "market_compare_status": "candidate_quote_missing_price",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_quote_missing_price"
    assert row["price_context_market_status"] == "candidate_quote_missing_price"
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"candidate_quote_missing_price": 1}


def test_missing_raw_price_is_diagnosed_without_default_flag(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(entry_price=0.5, entry_price_raw=None, entry_price_defaulted=False)])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "missing_raw_price"


def test_invalid_raw_price_is_diagnosed_as_price_blocker(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(entry_price=1.2, entry_price_raw=1.2, entry_price_defaulted=False)])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "invalid_raw_price"


def test_non_money_lane_missing_price_is_diagnostic_not_operator_watch_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_observation",
                side="WAIT",
                strategy_bucket=None,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "non_actionable:defaulted_price"
    assert row["price_required_for_strict_watch"] is False
    assert "price_defaulted_or_missing" not in row["blockers"]
    assert "not_money_lane_strategy" in row["blockers"]
    assert payload["summary"]["by_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["by_price_relevance_class"] == {"non_actionable:defaulted_price": 1}
    assert payload["summary"]["by_required_price_diagnostic_class"] == {}
    assert payload["summary"]["price_default_bottleneck_status"] == "clear_non_actionable_defaults_only"
    assert payload["summary"]["price_default_operator_status"] == "not_current_strict_bottleneck"
    assert "none are gate-relevant strict candidates" in payload["summary"]["price_default_operator_interpretation"]
    assert payload["summary"]["price_default_diagnostic_actions"] == [
        {
            "context": "missing_preflip_snapshot_current",
            "rows": 1,
            "severity": "P2",
            "next_action": "restore current preflip snapshot coverage for this city/date",
        }
    ]
    assert payload["summary"]["price_defaulted_rows"] == 1
    assert payload["summary"]["price_defaulted_gate_relevant_rows"] == 0
    assert payload["summary"]["by_defaulted_price_non_actionable_reason"] == {"missing_preflip_city_snapshot|passed|entry_window": 1}
    assert payload["summary"]["price_blocker_icaos"] == []


def test_source_advisory_blocks_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row()],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_gate_relevant_conflict"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" in row["blockers"]
    assert payload["summary"]["by_source_diagnostic_class"] == {"source_advisory_conflict": 1}
    assert payload["summary"]["by_source_repair_class"] == {"source_gate_relevant_conflict": 1}
    assert any(
        item["repair_class"] == "source_diagnostic:source_gate_relevant_conflict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_source_advisory_shadow_is_not_reported_as_gate_relevant_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                paper_timing_label="late_hold",
            )
        ],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" not in row["blockers"]
    assert payload["summary"]["by_source_repair_class"] == {"source_advisory_shadow": 1}
    assert any(
        item["repair_class"] == "source_diagnostic:source_advisory_shadow"
        and item["priority"] == "P3"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "source_diagnostic:source_gate_relevant_conflict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_timing_allowed_source_advisory_shadow_does_not_mask_core_gate_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                diagnostic_blocker_class="core_market",
                diagnostic_blocker_subclass="core_market_not_confirming_strategy",
                diagnostic_blocker_reason_group="core_market_not_confirming_strategy",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
        preflip_rows=[preflip_row()],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["timing_allowed_failure_class"] == "brain_gate_not_allowed"
    assert "source_shadow:source_advisory_conflict" in row["timing_allowed_failure_factors"]
    assert row["timing_allowed_core_repair_class"] == "brain_gate_repair_needed"
    assert not any(
        item["repair_class"] == "timing_window_no_strict_candidate:source_not_clean_for_strict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_current_decision_source_repair_keeps_hard_source_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="ZBAA", city="Beijing")],
        source_rows=[
            {
                "icao": "ZBAA",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "source_conflict",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "ZBAA",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_repair_required"
    assert "source_not_clean_for_strict_signal:source_repair_required" in row["blockers"]
    assert "current_decision_source_repair_required" in row["blockers"]


def test_current_decision_non_repair_downgrades_stale_hard_source_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="EGLC", city="London")],
        source_rows=[
            {
                "icao": "EGLC",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "source_repair_required",
                "issues": "source_conflict",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "EGLC",
                "brain_verdict": "brain_weather_watch",
                "source_trust": "medium_weather_trust",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" in row["blockers"]
    assert "current_decision_source_repair_required" not in row["blockers"]


def test_current_decision_blocks_stale_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="LLBG", city="Tel Aviv")],
        decision_rows=[
            {
                "icao": "LLBG",
                "brain_verdict": "brain_late_context",
                "source_trust": "late_context_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["current_brain_verdict"] == "brain_late_context"
    assert row["current_source_trust"] == "late_context_only"
    assert row["decision_snapshot_mismatch"] is True
    assert "current_decision_not_strict_ready:brain_late_context" in row["blockers"]
    assert payload["summary"]["decision_snapshot_mismatch_icaos"] == ["LLBG"]
    assert payload["summary"]["decision_snapshot_mismatch_status"] == "gate_relevant_mismatch"
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_icaos"] == ["LLBG"]
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_rows"] == 1


def test_non_strict_decision_snapshot_mismatch_is_non_actionable_summary_noise(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="ZBAA",
                city="Beijing",
                paper_permission="paper_watch_only_brain_uncertain",
                diagnostic_blocker_class="timing",
                brain_verdict="brain_blocked_source",
            )
        ],
        decision_rows=[
            {
                "icao": "ZBAA",
                "brain_verdict": "brain_late_context",
                "source_trust": "late_context_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["decision_snapshot_mismatch"] is True
    assert row["price_required_for_strict_watch"] is False
    assert payload["summary"]["decision_snapshot_mismatch_icaos"] == ["ZBAA"]
    assert payload["summary"]["decision_snapshot_mismatch_status"] == "non_actionable_rows_only"
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_icaos"] == []
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_rows"] == 0


def test_daytime_warsaw_operator_watch_candidate_can_pass(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EPWA",
                city="Warsaw",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=25,
                entry_price=0.015,
                entry_price_raw=0.015,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is True
    assert row["local_hour_at_signal"] == 14.0
    assert "late_local_time_for_tg_watch" not in row["blockers"]


def test_evening_warsaw_operator_watch_candidate_is_blocked(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    icao="EPWA",
                    city="Warsaw",
                    strategy="pre_peak_stall_upper_NO",
                    side="NO",
                    strategy_bucket=25,
                    entry_price=0.015,
                    entry_price_raw=0.015,
                )
            ]
        },
    )

    payload = board.build_payload(paper_json=paper, generated_at_utc="2026-06-08T17:09:00+00:00")

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["local_hour_at_signal"] == 19.15
    assert "late_local_time_for_tg_watch" in row["blockers"]
