from __future__ import annotations

from scripts.build_city_maturity_report import build_maturity_rows, classify_maturity, read_existing_audit_rows


def test_trade_ready_city_is_micro_live_ready():
    row = classify_maturity(
        {
            "icao": "UUWW",
            "name": "Moscow",
            "polymarket_city": "moscow",
            "base_status": "TRADE_ALERT_BASE_OK",
            "runtime_snapshot_days": 32,
        }
    )

    assert row["maturity_stage"] == "trade_base_ready"
    assert row["trade_readiness"] == "live_micro_allowed_by_current_guardrails"
    assert row["remaining_forward_days"] == 0


def test_shadow_forward_city_shows_remaining_days():
    row = classify_maturity(
        {
            "icao": "RKPK",
            "name": "Busan",
            "polymarket_city": "busan",
            "base_status": "SHADOW_BASE_OK_FORWARD_REQUIRED",
            "runtime_snapshot_days": 2,
        }
    )

    assert row["maturity_stage"] == "shadow_collecting_forward"
    assert row["trade_readiness"] == "not_for_live_yet"
    assert row["remaining_forward_days"] == 5
    assert "5 forward" in row["blocking_reason"]


def test_closeout_review_city_stays_gated_even_with_forward_days():
    row = classify_maturity(
        {
            "icao": "RKSI",
            "name": "Seoul",
            "polymarket_city": "seoul",
            "base_status": "SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED",
            "runtime_snapshot_days": 8,
        }
    )

    assert row["maturity_stage"] == "shadow_closeout_review"
    assert row["trade_readiness"] == "not_for_live_yet"
    assert row["remaining_forward_days"] == 0
    assert "settlement/source" in row["blocking_reason"]


def test_build_maturity_rows_keeps_all_audit_rows():
    rows = build_maturity_rows(
        [
            {"icao": "UUWW", "base_status": "TRADE_ALERT_BASE_OK"},
            {"icao": "RKPK", "base_status": "SHADOW_BASE_OK_FORWARD_REQUIRED", "runtime_snapshot_days": 2},
        ]
    )

    assert [row["icao"] for row in rows] == ["UUWW", "RKPK"]


def test_read_existing_audit_rows_for_fast_operator_rebuild(tmp_path):
    audit = tmp_path / "city_trade_base_audit.csv"
    audit.write_text(
        "icao,name,polymarket_city,base_status,runtime_snapshot_days\n"
        "WMKK,Kuala Lumpur,kuala-lumpur,SHADOW_BASE_NEEDS_CLOSEOUT_PROOF,3\n",
        encoding="utf-8",
    )

    rows = read_existing_audit_rows(audit)

    assert rows == [
        {
            "icao": "WMKK",
            "name": "Kuala Lumpur",
            "polymarket_city": "kuala-lumpur",
            "base_status": "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF",
            "runtime_snapshot_days": "3",
        }
    ]
