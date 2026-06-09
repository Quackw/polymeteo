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
) -> dict:
    diagnostic = tmp_path / "diagnostic.json"
    paper = tmp_path / "paper.json"
    p2 = tmp_path / "p2.json"
    tg = tmp_path / "tg.json"
    freshness = tmp_path / "freshness.json"
    soft = tmp_path / "soft.json"
    money = tmp_path / "money.json"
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
    write_json(freshness, {"summary": freshness_summary or {"status": "fresh", "severity": "OK", "queue_age_sec": 2}})
    write_json(soft, {"summary": soft_summary or {"soft_support_verdict": "wait_more_soft_support_closes"}})
    write_json(money, {"summary": {"money_candidate_strategies": ["pre_peak_stall_upper_NO", "confirmed_bucket_lag"]}})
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
        freshness_json=freshness,
        soft_control_json=soft,
        money_lane_json=money,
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
                "next_action": "tighten_primary_vs_runner_weather_separation",
                "closure_criterion": "primary vs runner separation is wide enough",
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
    )

    decisions = {row["workstream"]: row["decision"] for row in payload["rows"]}
    assert decisions["evidence_freshness"] == "repair_freshness_before_closeout_judgment"
    assert decisions["p2_money_repair"] == "repair_before_promotion"
    assert decisions["telegram_review_blocker"] == "keep_review_or_blocked"
    assert payload["summary"]["freshness_severity"] == "P1"
    assert payload["summary"]["p2_by_gap"]["runner_up_too_close"] == 1
    assert payload["summary"]["telegram_by_state"]["review_only"] == 1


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
