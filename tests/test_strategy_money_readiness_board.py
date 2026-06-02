from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_money_readiness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    inventory_rows: list[dict] | None = None,
    stake_rows: list[dict] | None = None,
    action_rows: list[dict] | None = None,
    pre_peak_rows: list[dict] | None = None,
    printed_rows: list[dict] | None = None,
    execution_rows: list[dict] | None = None,
) -> dict:
    inventory = tmp_path / "inventory.json"
    stake = tmp_path / "stake.json"
    action = tmp_path / "action.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed = tmp_path / "printed.json"
    execution = tmp_path / "execution.json"
    write_json(inventory, {"rows": inventory_rows or []})
    write_json(stake, {"rows": stake_rows or []})
    write_json(action, {"rows": action_rows or []})
    write_json(pre_peak, {"rows": pre_peak_rows or []})
    write_json(printed, {"rows": printed_rows or []})
    write_json(execution, {"rows": execution_rows or []})
    return board.build_payload(
        strategy_inventory_json=inventory,
        current_stake_json=stake,
        money_action_json=action,
        pre_peak_drilldown_json=pre_peak,
        printed_v2_noise_json=printed,
        strategy_execution_json=execution,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_strategy_money_board_prioritizes_stake_ready_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        inventory_rows=[{"strategy": "pre_peak_stall_upper_NO", "helicopters": 10, "manual_micro_ready": 2}],
        stake_rows=[
            {
                "strategy": "pre_peak_stall_upper_NO",
                "icao": "KLGA",
                "side": "NO",
                "bucket": 70,
                "readiness_status": "stake_ready_review",
                "readiness_score": 100,
                "recommended_stake_usd": 1,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy"] == "pre_peak_stall_upper_NO"
    assert row["strategy_money_status"] == "stake_ready_review"
    assert payload["summary"]["stake_ready_strategies"] == ["pre_peak_stall_upper_NO"]
    assert payload["money_allowed_by_this_report"] is False


def test_strategy_money_board_keeps_printed_noise_in_manual_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        inventory_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "helicopters": 69,
                "died": 50,
                "manual_micro_ready": 9,
                "blockers": ["too_many_dead_signals"],
            }
        ],
        printed_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "NZWN",
                "side": "YES",
                "noise_filter_status": "manual_review_with_noise",
                "noise_filter_score": 108,
                "noise_filter_blockers": ["missing_current_or_proven_forward_signal"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_money_status"] == "manual_review_with_blockers"
    assert "too_many_dead_signals" in row["strategy_money_blockers"]
    assert payload["summary"]["manual_review_strategies"] == ["printed_bucket_market_lag_v2"]


def test_strategy_money_board_surfaces_tighten_filters(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        printed_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "KMIA",
                "side": "YES",
                "noise_filter_status": "tighten_or_deprioritize",
                "noise_filter_score": 25,
                "noise_filter_blockers": ["too_many_dead_signals"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_money_status"] == "tighten_filters"
    assert payload["summary"]["tighten_strategies"] == ["printed_bucket_market_lag_v2"]
