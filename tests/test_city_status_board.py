from __future__ import annotations

from scripts.build_city_status_board import board_lane, build_board_rows


def test_board_lane_maps_trade_ready_city():
    lane = board_lane(
        {"decision": "KEEP_LIVE_BASE"},
        {"maturity_stage": "trade_base_ready", "trade_readiness": "live_micro_allowed_by_current_guardrails"},
    )

    assert lane == "trade_ready"


def test_board_lane_maps_promotion_review_city():
    lane = board_lane(
        {"decision": "PROMOTION_REVIEW"},
        {"maturity_stage": "shadow_collecting_forward", "trade_readiness": "not_for_live_yet"},
    )

    assert lane == "promotion_review"


def test_board_lane_maps_blockers_and_support_only():
    assert board_lane({"decision": "BLOCK_CLOSEOUT_REVIEW"}, {"maturity_stage": "shadow_closeout_review"}) == (
        "closeout_blocked"
    )
    assert board_lane({"decision": "BLOCK_SOURCE_PROOF"}, {"maturity_stage": "shadow_needs_closeout_proof"}) == (
        "thin_base"
    )
    assert board_lane({"decision": "HOLD_SUPPORT_ONLY"}, {"maturity_stage": "support_only"}) == "support_only"


def test_build_board_rows_keeps_promotion_review_manual_only():
    rows = build_board_rows(
        maturity_payload={
            "rows": [
                {
                    "icao": "RKPK",
                    "name": "Busan",
                    "maturity_stage": "shadow_collecting_forward",
                    "trade_readiness": "not_for_live_yet",
                    "forward_snapshot_days": 14,
                    "remaining_forward_days": 0,
                    "base_status": "SHADOW_BASE_OK_FORWARD_REQUIRED",
                }
            ]
        },
        promotion_payload={
            "rows": [
                {
                    "icao": "RKPK",
                    "city": "Busan",
                    "decision": "PROMOTION_REVIEW",
                    "next_action": "Manual review required.",
                }
            ]
        },
        audit_rows=[
            {
                "icao": "RKPK",
                "closeout_evidence_status": "wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=6",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["lane"] == "promotion_review"
    assert rows[0]["micro_live_status"] == "manual_decision_required"
    assert rows[0]["liquidity_status"] == "manual_check_required"


def test_build_board_rows_marks_thin_base_not_allowed():
    rows = build_board_rows(
        maturity_payload={
            "rows": [
                {
                    "icao": "KATL",
                    "name": "Atlanta",
                    "maturity_stage": "shadow_needs_closeout_proof",
                    "trade_readiness": "not_for_live_yet",
                    "base_status": "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF",
                }
            ]
        },
        promotion_payload={"rows": [{"icao": "KATL", "decision": "BLOCK_SOURCE_PROOF"}]},
        audit_rows=[{"icao": "KATL", "issues": "thin_forecast_error_memory"}],
    )

    assert rows[0]["lane"] == "thin_base"
    assert rows[0]["source_proof_status"] == "missing_closeout_proof"
    assert rows[0]["micro_live_status"] == "not_allowed"
