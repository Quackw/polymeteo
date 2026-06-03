from __future__ import annotations

import json
from pathlib import Path

from scripts import paper_pnl_attribution_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict] | None = None,
    bucket_rows: list[dict] | None = None,
    filter_summary: dict | None = None,
    city_rows: list[dict] | None = None,
    stake_rows: list[dict] | None = None,
    execution_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    bucket = tmp_path / "bucket.json"
    bucket_score = tmp_path / "bucket_score.json"
    filter_audit = tmp_path / "filter.json"
    city = tmp_path / "city.json"
    stake = tmp_path / "stake.json"
    execution = tmp_path / "execution.json"
    write_json(paper, {"rows": paper_rows or []})
    write_json(bucket, {"rows": bucket_rows or []})
    write_json(bucket_score, {"summary": {"closed": len(bucket_rows or []), "paper_pnl_usd": 3.0}})
    write_json(filter_audit, {"summary": filter_summary or {}})
    write_json(city, {"rows": city_rows or []})
    write_json(stake, {"rows": stake_rows or []})
    write_json(execution, {"rows": execution_rows or []})
    return board.build_payload(
        paper_closeout_json=paper,
        bucket_flip_exit_json=bucket,
        bucket_flip_scoreboard_json=bucket_score,
        filter_audit_json=filter_audit,
        execution_money_json=execution,
        stake_readiness_json=stake,
        city_money_json=city,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )


def test_profitable_strategy_group_is_promoted_as_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "RJTT",
                "strategy_code": "THERMAL_CORE_printed_bucket_market_lag_v2",
                "label": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 26,
                "status": "win",
                "paper_pnl_usd": 1.0,
                "paper_stake_usd": 1.0,
                "price": 0.1,
            }
            for _ in range(5)
        ],
    )

    assert payload["summary"]["closed_rows"] == 5
    assert payload["summary"]["paper_pnl_usd"] == 5.0
    assert payload["summary"]["profitable_strategy_groups"] == 1
    assert payload["top_profitable_strategies"][0]["name"] == "printed_bucket_market_lag_v2"
    assert payload["money_allowed_by_this_report"] is False


def test_toxic_strategy_group_is_marked_for_filter_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "RCSS",
                "strategy_code": "THERMAL_CORE_yes_ladder_hot",
                "label": "yes_ladder_hot",
                "side": "YES",
                "bucket_c": 31,
                "status": "loss",
                "paper_pnl_usd": -1.0,
                "paper_stake_usd": 1.0,
                "price": 0.2,
            }
            for _ in range(6)
        ],
    )

    assert payload["summary"]["toxic_strategy_groups"] == 1
    assert payload["top_toxic_strategies"][0]["name"] == "yes_ladder_hot"
    assert payload["top_toxic_strategies"][0]["paper_pnl_usd"] == -6.0


def test_bucket_flip_closed_rows_join_attribution(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        bucket_rows=[
            {
                "is_closed": True,
                "icao": "RKPK",
                "strategy": "bucket_flip_printed_YES",
                "promotion_class": "bucket_flip_printed_yes",
                "side": "YES",
                "bucket_c": 22,
                "entry_price": 0.05,
                "exit_price": 0.25,
                "paper_pnl_usd": 4.0,
                "stake_usd": 1.0,
                "exit_status": "target_hit",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_board"] == "thermal_core_bucket_flip_exit_monitor"
    assert row["strategy"] == "bucket_flip_printed_YES"
    assert payload["summary"]["paper_pnl_usd"] == 4.0


def test_manual_candidate_waits_for_current_forward_clean(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        city_rows=[
            {
                "icao": "NZWN",
                "city": "Wellington",
                "operational_status": "manual_review_candidate",
                "money_status": "manual_micro_ready",
                "money_strategy": "printed_bucket_market_lag_v2",
                "money_side": "YES",
                "money_bucket": 20,
                "money_score": 100,
                "blockers": ["missing_current_forward_clean"],
            }
        ],
        stake_rows=[
            {
                "icao": "NZWN",
                "readiness_status": "wait_forward_signal",
                "blockers": ["forward:missing_current_pre_helicopter_signal"],
            }
        ],
        execution_rows=[
            {
                "icao": "NZWN",
                "money_status": "paper_rehearsal",
                "blockers": ["missing_current_pre_helicopter_signal"],
            }
        ],
    )

    candidate = payload["manual_candidate_rows"][0]
    assert candidate["package_status"] == "wait_current_forward_clean"
    assert payload["summary"]["wait_current_forward_clean"] == 1
    assert payload["summary"]["candidate_now_review_only"] == 0
