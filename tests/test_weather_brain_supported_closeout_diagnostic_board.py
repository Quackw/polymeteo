from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from scripts import weather_brain_supported_closeout_diagnostic_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "local_date": "2026-06-08",
        "strategy": "pre_peak_stall_upper_NO",
        "source_board": "strategy_decision_board",
        "side": "NO",
        "strategy_bucket": 90,
        "paper_permission": "paper_sim_weather_supported",
        "base_paper_permission": "paper_sim_weather_supported",
        "paper_outcome": "paper_pending_truth",
        "weather_brain_gate": "profile_supports_upper_no_caution",
    }
    row.update(overrides)
    return row


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-08",
        "truth_bucket": 82,
        "audit_verdict": "exact_hit",
        "truth_source": "thermal_core_paper_order_closeout",
        "detected_at_utc": "2026-06-09T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def closeout_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-08",
        "status": "pending_closeout",
        "resolution_basis": "open_or_current_day",
        "timestamp_utc": "2026-06-08T12:00:00+00:00",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    truth_rows: list[dict] | None = None,
    closeout_rows: list[dict] | None = None,
    settlement_rows: list[dict] | None = None,
    money_lane_summary: dict | None = None,
    today: date = date(2026, 6, 8),
) -> dict:
    paper = tmp_path / "paper.json"
    truth = tmp_path / "truth.json"
    closeout = tmp_path / "closeout.json"
    settlement = tmp_path / "settlement.json"
    money_lane = tmp_path / "money_lane.json"
    write_json(paper, {"rows": paper_rows})
    write_json(truth, {"rows": truth_rows or []})
    write_json(closeout, {"rows": closeout_rows or []})
    write_json(settlement, {"rows": settlement_rows or []})
    write_json(money_lane, {"summary": money_lane_summary or {}})
    return board.build_payload(
        paper_json=paper,
        truth_json=truth,
        closeout_json=closeout,
        settlement_json=settlement,
        money_lane_json=money_lane,
        generated_at_utc="2026-06-08T12:00:00+00:00",
        today=today,
    )


def test_diagnostic_marks_current_day_as_open_day(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row()],
        truth_rows=[truth_row(truth_bucket=None, audit_verdict="pending_truth")],
        closeout_rows=[closeout_row()],
    )

    row = payload["rows"][0]
    assert row["lane"] == "strict_supported"
    assert row["pending_reason"] == "open_day"
    assert payload["summary"]["strict_supported_rows"] == 1
    assert payload["summary"]["supported_closed_rows"] == 0
    assert payload["summary"]["all_supported_closed_rows"] == 0
    assert payload["summary"]["supported_pending_rows"] == 1
    assert payload["summary"]["all_supported_pending_rows"] == 1
    assert payload["summary"]["strict_pending_reasons"]["open_day"] == 1
    assert payload["strict_supported_rows"] == 1
    assert payload["supported_closed_rows"] == 0
    assert payload["all_supported_closed_rows"] == 0
    assert payload["pending_reason_counts"]["open_day"] == 1


def test_diagnostic_finds_ready_to_score_join_break(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row(local_date="2026-06-07")],
        truth_rows=[truth_row(local_date="2026-06-07", truth_bucket=82, audit_verdict="exact_hit")],
        today=date(2026, 6, 8),
    )

    row = payload["rows"][0]
    assert row["pending_reason"] == "ready_to_score"
    assert payload["summary"]["ready_to_score_rows"] == 1
    assert "rerun truth/paper simulator" in payload["summary"]["next_action"]


def test_diagnostic_marks_untrusted_price_as_not_scored(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                local_date="2026-06-07",
                paper_outcome="paper_untrusted_price",
                price_trust_status="untrusted",
                price_untrusted_reason="untrusted_extreme_thermal_core_strategy_price",
            )
        ],
        truth_rows=[truth_row(local_date="2026-06-07", truth_bucket=82, audit_verdict="exact_hit")],
        closeout_rows=[closeout_row(local_date="2026-06-07", status="win", actual_market_bucket=82)],
        today=date(2026, 6, 8),
    )

    row = payload["rows"][0]
    assert row["pending_reason"] == "untrusted_price_not_scored"
    assert row["pending_detail"] == "untrusted_extreme_thermal_core_strategy_price"
    assert payload["summary"]["ready_to_score_rows"] == 0
    assert payload["summary"]["untrusted_price_not_scored_rows"] == 1
    assert payload["summary"]["strict_pending_reasons"]["untrusted_price_not_scored"] == 1
    assert "require trusted paper entry price" in payload["summary"]["next_action"]


def test_diagnostic_marks_missing_closeout_for_past_day(tmp_path: Path) -> None:
    payload = build(tmp_path, paper_rows=[paper_row(local_date="2026-06-07")], today=date(2026, 6, 8))

    row = payload["rows"][0]
    assert row["pending_reason"] == "missing_closeout"
    assert payload["summary"]["join_repair_rows"] == 1


def test_diagnostic_marks_date_mismatch_when_other_closeout_date_exists(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row(local_date="2026-06-07")],
        closeout_rows=[closeout_row(local_date="2026-06-06", status="win", actual_market_bucket=82)],
        today=date(2026, 6, 8),
    )

    row = payload["rows"][0]
    assert row["pending_reason"] == "date_mismatch"
    assert "2026-06-06" in row["pending_detail"]


def test_diagnostic_separates_soft_supported_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(paper_permission="paper_sim_weather_supported_soft", base_paper_permission="paper_sim_weather_supported_soft")
        ],
        closeout_rows=[closeout_row()],
    )

    assert payload["rows"][0]["lane"] == "soft_supported"
    assert payload["summary"]["soft_supported_rows"] == 1
    assert payload["summary"]["strict_supported_rows"] == 0
    assert payload["summary"]["supported_closed_rows"] == 0
    assert payload["summary"]["all_supported_closed_rows"] == 0
    assert payload["summary"]["supported_pending_rows"] == 0
    assert payload["summary"]["all_supported_pending_rows"] == 1


def test_diagnostic_summarizes_soft_closed_performance(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="EFHK",
                city="Helsinki",
                paper_permission="paper_sim_weather_supported_soft",
                base_paper_permission="paper_sim_weather_supported_soft",
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=2.4483,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
            paper_row(
                icao="UUWW",
                city="Moscow",
                paper_permission="paper_sim_weather_supported_soft",
                base_paper_permission="paper_sim_weather_supported_soft",
                paper_outcome="paper_loss",
                paper_win=False,
                paper_pnl_usd=-1.0,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
        ],
        today=date(2026, 6, 9),
    )

    summary = payload["summary"]
    assert summary["soft_closed_rows"] == 2
    assert summary["soft_wins"] == 1
    assert summary["soft_losses"] == 1
    assert summary["soft_win_rate"] == 0.5
    assert summary["soft_pnl_usd"] == 1.4483
    assert summary["all_supported_win_rate"] == 0.5
    assert summary["all_supported_pnl_usd"] == 1.4483
    assert summary["soft_closed_performance_by_gate"] == {
        "runner_visible_but_brain_uncertain": {
            "closed_rows": 2,
            "wins": 1,
            "losses": 1,
            "win_rate": 0.5,
            "pnl_usd": 1.4483,
        }
    }
    assert [row["icao"] for row in summary["soft_closed_details"]] == ["EFHK", "UUWW"]


def test_diagnostic_separates_closed_money_lane_from_research_scope(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="RKSI",
                city="Seoul",
                strategy="post_peak_upper_NO",
                side="NO",
                strategy_bucket=24,
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=249.0,
            ),
            paper_row(
                icao="KMIA",
                city="Miami",
                strategy="pre_peak_stall_upper_NO",
                paper_outcome="paper_loss",
                paper_win=False,
                paper_pnl_usd=-1.0,
            ),
        ],
        money_lane_summary={"money_candidate_strategies": ["confirmed_bucket_lag", "pre_peak_stall_upper_NO"]},
        today=date(2026, 6, 9),
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["RKSI"]["lane"] == "strict_supported"
    assert by_icao["RKSI"]["money_lane_scope"] == "research_only"
    assert by_icao["RKSI"]["money_lane_scope_reason"] == "strategy_not_in_money_lane"
    assert by_icao["KMIA"]["money_lane_scope"] == "money_lane"
    summary = payload["summary"]
    assert summary["supported_closed_rows"] == 2
    assert summary["money_lane_supported_closed_rows"] == 1
    assert summary["money_lane_supported_pnl_usd"] == -1.0
    assert summary["research_supported_closed_rows"] == 1
    assert summary["research_supported_pnl_usd"] == 249.0


def test_diagnostic_marks_policy_blocked_supported_base(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                paper_permission="paper_review_only_city_quarantine",
                base_paper_permission="paper_sim_weather_supported",
                operational_policy_reason="city_quarantine:EDDM",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["lane"] == "strict_policy_blocked"
    assert row["pending_reason"] == "blocked_by_policy"
    assert row["pending_detail"] == "city_quarantine:EDDM"
