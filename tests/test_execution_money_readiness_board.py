from __future__ import annotations

import json
from pathlib import Path

from scripts import execution_money_readiness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    decision_rows: list[dict] | None = None,
    alignment_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
    city_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
) -> dict:
    decisions = tmp_path / "decisions.json"
    alignment = tmp_path / "alignment.json"
    forward = tmp_path / "forward.json"
    city = tmp_path / "city.json"
    pre = tmp_path / "pre.json"
    write_json(decisions, {"rows": decision_rows or []})
    write_json(alignment, {"rows": alignment_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    write_json(city, {"rows": city_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    return board.build_payload(
        strategy_decision_json=decisions,
        core_alignment_json=alignment,
        forward_monitor_json=forward,
        city_money_json=city,
        pre_helicopter_json=pre,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )


def test_execution_money_ready_requires_forward_clean_and_core_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "price": 0.11,
                "decision": "manual_micro_candidate",
            }
        ],
        alignment_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "alignment": "core_strategy_aligned",
            }
        ],
        forward_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "monitor_status": "forward_clean_candidate",
                "move_from_entry_to_max": 0.4,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "manual_micro_ready"
    assert row["recommended_stake_usd"] == 1
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["manual_micro_ready"] == 1


def test_execution_money_review_when_forward_clean_lacks_core_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "price": 0.13,
                "decision": "manual_micro_candidate",
            }
        ],
        alignment_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "alignment": "strategy_without_core",
            }
        ],
        forward_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "monitor_status": "forward_clean_candidate",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "manual_micro_review"
    assert "strategy_without_core" in row["blockers"]
    assert row["recommended_stake_usd"] == 0


def test_execution_money_blocks_core_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 33,
                "price": 0.04,
                "decision": "paper_rehearsal",
            }
        ],
        alignment_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 33,
                "alignment": "core_conflicts_strategy",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "blocked"
    assert "core_conflicts_strategy" in row["blockers"]


def test_execution_money_blocks_city_source_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "SBGR",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "decision": "paper_rehearsal",
            }
        ],
        city_rows=[{"icao": "SBGR", "money_status": "blocked_repair", "rating": "D"}],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "blocked"
    assert "city_money_status:blocked_repair" in row["blockers"]


def test_execution_money_blocks_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "decision": "paper_rehearsal",
            }
        ],
        forward_rows=[
            {
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "monitor_status": "too_late_after_fact",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "blocked"
    assert "late_or_after_fact" in row["blockers"]
