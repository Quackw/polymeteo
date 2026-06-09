from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_focus_execution_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    decision_rows: list[dict] | None = None,
    queue_rows: list[dict] | None = None,
    promotion_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
) -> dict:
    decisions = tmp_path / "decisions.json"
    playbook = tmp_path / "playbook.json"
    queue = tmp_path / "queue.json"
    promo = tmp_path / "promo.json"
    pre = tmp_path / "pre.json"
    write_json(decisions, {"rows": decision_rows or []})
    write_json(
        playbook,
        {
            "rows": [
                {
                    "strategy": "printed_bucket_market_lag_v2",
                    "what_we_buy": "Exact bucket YES",
                    "thesis": "Buy cheap YES before repricing",
                },
                {
                    "strategy": "pre_peak_stall_upper_NO",
                    "what_we_buy": "Upper bucket NO",
                    "thesis": "Buy upper NO when heating stalls",
                },
            ]
        },
    )
    write_json(queue, {"rows": queue_rows or []})
    write_json(promo, {"rows": promotion_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    return board.build_payload(
        decision_json=decisions,
        playbook_json=playbook,
        queue_json=queue,
        promotion_matrix_json=promo,
        pre_helicopter_json=pre,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def lane(payload: dict, strategy: str) -> dict:
    return next(row for row in payload["rows"] if row["strategy"] == strategy)


def test_focus_board_splits_printed_yes_and_pre_peak_no_lanes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "decision": "shadow_only_strategy_policy",
                "base_decision": "paper_rehearsal",
                "icao": "KATL",
                "side": "YES",
                "bucket": 82,
                "price": 0.225,
                "decision_score": 45,
                "operational_policy_reason": "shadow_only_strategy:printed_bucket_market_lag_v2",
            },
            {
                "strategy": "pre_peak_stall_upper_NO",
                "decision": "watch_only",
                "icao": "RCSS",
                "side": "NO",
                "bucket": 31,
                "decision_score": 50,
            },
        ],
    )

    printed = lane(payload, "printed_bucket_market_lag_v2")
    pre_peak = lane(payload, "pre_peak_stall_upper_NO")
    assert printed["side"] == "YES"
    assert printed["lane_status"] == "shadow_only_review_lane"
    assert printed["policy_overrides"] == {"shadow_only_strategy:printed_bucket_market_lag_v2": 1}
    assert "Exact bucket YES" in printed["what_we_buy"]
    assert pre_peak["side"] == "NO"
    assert pre_peak["lane_status"] == "watch_only_lane"
    assert "Upper bucket NO" in pre_peak["what_we_buy"]


def test_focus_board_summarizes_evidence_and_promotion_candidates(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue_rows=[
            {"strategy": "printed_bucket_market_lag_v2", "icao": "NZWN", "outcome": "helicopter"},
            {"strategy": "printed_bucket_market_lag_v2", "icao": "NZWN", "outcome": "died"},
        ],
        promotion_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "promotion_bucket": "paper_first_candidate",
                "icao": "NZWN",
                "side": "YES",
                "helicopters": 3,
                "died": 1,
                "best_entry_price": 0.105,
            }
        ],
    )

    printed = lane(payload, "printed_bucket_market_lag_v2")
    assert printed["evidence"]["helicopters"] == 1
    assert printed["evidence"]["died"] == 1
    assert printed["paper_first_or_watch_priority"][0]["icao"] == "NZWN"


def test_focus_board_keeps_money_closed(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "decision": "shadow_only_strategy_policy",
                "base_decision": "manual_micro_candidate",
                "icao": "RCSS",
                "side": "YES",
                "bucket": 31,
                "decision_score": 95,
                "operational_policy_reason": "shadow_only_strategy:printed_bucket_market_lag_v2",
            }
        ],
    )

    printed = lane(payload, "printed_bucket_market_lag_v2")
    assert payload["money_allowed_by_this_report"] is False
    assert printed["money_allowed_by_this_report"] is False
    assert payload["summary"]["manual_micro_candidate_total"] == 0


def test_focus_board_marks_quarantine_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "strategy": "pre_peak_stall_upper_NO",
                "decision": "review_only_city_quarantine",
                "base_decision": "manual_micro_candidate",
                "icao": "HKO",
                "side": "NO",
                "bucket": 31,
                "decision_score": 80,
                "operational_policy_reason": "city_quarantine:HKO",
            }
        ],
    )

    pre_peak = lane(payload, "pre_peak_stall_upper_NO")
    assert pre_peak["lane_status"] == "city_quarantine_review_lane"
    assert pre_peak["policy_overrides"] == {"city_quarantine:HKO": 1}
