from __future__ import annotations

from trading.project_auto_trading_bot import AutoBotConfig
from scripts.promotion_matrix_live_gate_audit import (
    audit_shortlist_rows,
    build_live_candidate_queue,
    matrix_from_sources,
    summarize_candidate_queue,
)


def test_matrix_promotes_only_proven_buy_side_and_filter() -> None:
    matrix = matrix_from_sources(
        edge_lab_payload={
            "strategy_cards": [
                {
                    "code": "NO_upper_neighbor_overpriced",
                    "side": "NO",
                    "signals": 40,
                    "closed": 30,
                    "wins": 22,
                    "losses": 8,
                    "pending": 10,
                    "win_rate": 0.7333,
                    "avg_sanity_pnl_per_closed": 12.5,
                    "readiness": "micro_live_candidate",
                    "source": "strategy_scoreboard",
                },
                {
                    "code": "avoid_bad_yes",
                    "side": "FILTER",
                    "signals": 200,
                    "closed": 150,
                    "wins": 110,
                    "losses": 30,
                    "pending": 5,
                    "win_rate": 0.7857,
                    "avg_sanity_pnl_per_closed": 25.0,
                    "readiness": "filter_live_ready",
                    "source": "strategy_scoreboard",
                },
                {
                    "code": "YES_LR_breakout",
                    "side": "YES",
                    "signals": 20,
                    "closed": 12,
                    "wins": 6,
                    "losses": 6,
                    "win_rate": 0.5,
                    "readiness": "shadow_only",
                    "source": "strategy_scoreboard",
                },
            ]
        },
        edge_closeout_payload={},
    )

    by_strategy = {row["strategy"]: row for row in matrix}
    assert by_strategy["NO_upper_neighbor_overpriced"]["promotion_status"] == "live_micro_candidate"
    assert by_strategy["NO_upper_neighbor_overpriced"]["live_policy"] == "controlled_no_live_allowed"
    assert by_strategy["avoid_bad_yes"]["promotion_status"] == "filter_live_ready"
    assert by_strategy["avoid_bad_yes"]["live_policy"] == "filter_only_no_purchase"
    assert by_strategy["YES_LR_breakout"]["promotion_status"] == "shadow_only"
    assert by_strategy["YES_LR_breakout"]["live_policy"] == "yes_live_forbidden"


def test_matrix_adds_current_edge_radar_watchlist_as_shadow_only() -> None:
    matrix = matrix_from_sources(
        edge_lab_payload={"strategy_cards": []},
        edge_closeout_payload={
            "summary": {"observed_firehose_rows": 4},
            "groups": [
                {"closed": 0, "wins": 0, "losses": 0, "pending": 4},
            ],
            "city_groups": [{"icao": "LFPG", "city": "Paris", "pending": 4}],
        },
    )

    assert matrix[0]["strategy"] == "EDGE_RADAR_current_watchlist"
    assert matrix[0]["promotion_status"] == "shadow_watchlist"
    assert matrix[0]["live_policy"] == "no_live_bucket_watch_only"
    assert matrix[0]["pending"] == 4


def test_live_gate_audit_separates_wait_rows_from_order_rows() -> None:
    rows = [
        {
            "icao": "LFPG",
            "city": "Paris",
            "local_date": "2026-05-20",
            "bucket_c": 20,
            "side": "WAIT",
            "operator_action": "EDGE RADAR bucket watch",
        },
        {
            "icao": "ZSPD",
            "city": "Shanghai",
            "local_date": "2026-05-20",
            "bucket_c": 27,
            "side": "NO",
            "operator_action": "NO review upper-neighbor",
            "confidence": "high",
            "priority": "high",
            "trust_level": "medium",
            "edge_pct": -45,
            "no_price": 0.12,
        },
    ]

    audit = audit_shortlist_rows(
        rows,
        config=AutoBotConfig(
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_require_runtime_healthy=False,
            live_kill_switch_path=__import__("pathlib").Path("/tmp/nonexistent-polymeteo-test-kill-switch"),
        ),
        shortlist_generated_at_utc="2026-05-20T12:00:00+00:00",
        good_trade_fn=lambda row: {"status": "pass", "branch": "no_tail_overpriced", "blockers": []},
        blockers_fn=lambda row, config: [],
    )

    assert audit[0]["live_gate_status"] == "not_order_side"
    assert audit[0]["would_send_real_order"] is False
    assert audit[1]["quality_gate_status"] == "pass"
    assert audit[1]["live_gate_status"] == "pass"
    assert audit[1]["would_send_real_order"] is True


def test_live_candidate_queue_tracks_no_upper_pass_and_block_reasons() -> None:
    audit_rows = [
        {
            "icao": "ZSPD",
            "bucket_c": 27,
            "side": "NO",
            "quality_gate_status": "pass",
            "quality_branch": "no_tail_overpriced",
            "quality_trade_class": "NO_upper_neighbor_overpriced",
            "live_gate_status": "pass",
            "would_send_real_order": True,
            "no_price": 0.12,
            "edge_pct": -45,
            "stake_usd": 1.0,
            "operator_action": "NO review upper-neighbor",
            "blockers": [],
            "quality_blockers": [],
            "global_blockers": [],
            "local_blockers": [],
        },
        {
            "icao": "LTAC",
            "bucket_c": 22,
            "side": "NO",
            "quality_gate_status": "block",
            "quality_branch": "no_tail_overpriced",
            "quality_trade_class": "NO_upper_neighbor_overpriced",
            "live_gate_status": "block",
            "would_send_real_order": False,
            "no_price": 0.62,
            "edge_pct": -12,
            "operator_action": "NO review upper-neighbor",
            "blockers": ["good_trade_detector:branch_win_rate_too_low:no_tail_overpriced:0.50"],
            "quality_blockers": ["branch_win_rate_too_low:no_tail_overpriced:0.50"],
            "global_blockers": [],
            "local_blockers": ["good_trade_detector:branch_win_rate_too_low:no_tail_overpriced:0.50"],
        },
        {
            "icao": "LFPG",
            "bucket_c": 20,
            "side": "WAIT",
            "live_gate_status": "not_order_side",
        },
    ]

    queue = build_live_candidate_queue(audit_rows)
    summary = summarize_candidate_queue(queue)

    assert [row["icao"] for row in queue] == ["ZSPD", "LTAC"]
    assert queue[0]["status"] == "ready_to_send"
    assert queue[0]["primary_reason"] == "ready"
    assert queue[1]["status"] == "quality_blocked"
    assert queue[1]["primary_reason"] == "branch_win_rate_too_low:no_tail_overpriced:0.50"
    assert summary["rows"] == 2
    assert summary["ready_to_send"] == 1


def test_live_candidate_queue_marks_global_live_blocks_separately() -> None:
    queue = build_live_candidate_queue(
        [
            {
                "icao": "ZSPD",
                "bucket_c": 27,
                "side": "NO",
                "quality_gate_status": "pass",
                "quality_branch": "no_tail_overpriced",
                "quality_trade_class": "NO_upper_neighbor_overpriced",
                "live_gate_status": "block",
                "would_send_real_order": False,
                "operator_action": "NO review upper-neighbor",
                "blockers": ["kill_switch_exists:/tmp/kill"],
                "quality_blockers": [],
                "global_blockers": ["kill_switch_exists:/tmp/kill"],
                "local_blockers": [],
            }
        ]
    )

    assert queue[0]["status"] == "quality_pass_global_blocked"
    assert queue[0]["primary_reason"] == "kill_switch_exists:/tmp/kill"
