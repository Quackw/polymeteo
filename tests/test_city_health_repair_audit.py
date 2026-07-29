from __future__ import annotations

from pathlib import Path

from scripts import run_city_health_repair_audit as health_audit

build_health_rows = health_audit.build_health_rows


def _audit(
    icao: str,
    *,
    trade_alert_enabled: str = "false",
    shadow_mode: str = "true",
    daily_rows: str = "100",
    forecast_error_rows: str = "100",
    runtime_snapshot_days: str = "10",
    closeout: str = "wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=10",
    issues: str = "",
) -> dict[str, str]:
    return {
        "icao": icao,
        "name": icao,
        "polymarket_city": icao.lower(),
        "in_station_config": "true",
        "in_ui_active": "true",
        "trade_alert_enabled": trade_alert_enabled,
        "shadow_mode": shadow_mode,
        "source_url_has_icao": "true",
        "wu_location_matches_icao": "true",
        "daily_rows": daily_rows,
        "forecast_error_rows": forecast_error_rows,
        "runtime_snapshot_days": runtime_snapshot_days,
        "closeout_evidence_status": closeout,
        "issues": issues,
    }


def _board(
    icao: str,
    lane: str,
    *,
    forward_days: str = "10",
    remaining: str = "0",
    source: str = "wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=10",
    micro: str = "not_allowed",
    block_reason: str = "",
) -> dict[str, str]:
    return {
        "icao": icao,
        "city": icao,
        "lane": lane,
        "base_status": "TEST",
        "forward_snapshot_days": forward_days,
        "remaining_forward_days": remaining,
        "source_proof_status": source,
        "micro_live_status": micro,
        "block_reason": block_reason,
    }


def _promotion(icao: str, decision: str) -> dict[str, str]:
    return {"icao": icao, "decision": decision}


def test_trade_ready_city_is_green_when_base_and_gate_are_clean() -> None:
    rows = build_health_rows(
        board_rows=[
            _board("EPWA", "trade_ready", forward_days="44", micro="allowed_by_current_guardrails"),
        ],
        audit_rows=[
            _audit("EPWA", trade_alert_enabled="true", shadow_mode="false", closeout="not_required_for_current_audit"),
        ],
        promotion_rows=[_promotion("EPWA", "KEEP_LIVE_BASE")],
        source_rows=[{"icao": "EPWA", "topology_status": "quote_rows_present", "open_child_market_count": "5"}],
    )

    assert rows[0]["health_status"] == "green"
    assert rows[0]["repair_track"] == "stabilize_live_base"
    assert rows[0]["missing_gates"] == ""


def test_closeout_blocked_city_stays_red_until_source_is_resolved() -> None:
    rows = build_health_rows(
        board_rows=[
            _board(
                "ZGSZ",
                "closeout_blocked",
                source="wu_web_review_required:34/54;iem=14/54;forward=3",
                block_reason="settlement/source alignment still needs review",
            ),
        ],
        audit_rows=[
            _audit("ZGSZ", closeout="wu_web_review_required:34/54;iem=14/54;forward=3"),
        ],
        promotion_rows=[_promotion("ZGSZ", "BLOCK_CLOSEOUT_REVIEW")],
        source_rows=[{"icao": "ZGSZ", "topology_status": "quote_rows_present", "open_child_market_count": "8"}],
    )

    assert rows[0]["health_status"] == "red"
    assert rows[0]["repair_track"] == "source_closeout_rca"
    assert "closeout_proof_ok" in rows[0]["missing_gates"]


def test_weak_edge_city_without_liquidity_review_is_yellow_not_red(monkeypatch) -> None:
    monkeypatch.setattr(health_audit, "path_exists", lambda _path: True)
    rows = build_health_rows(
        board_rows=[
            _board(
                "ZUUU",
                "weak_edge",
                forward_days="1",
                remaining="6",
                source="external_proof_aligned:blockers_explained_by_drilldown",
                block_reason="source block lifted by external proof; edge/forward still not ready",
            ),
        ],
        audit_rows=[
            _audit("ZUUU", closeout="wu_web_review_required:21/24;iem=22/24;forward=1"),
        ],
        promotion_rows=[_promotion("ZUUU", "BLOCK_CLOSEOUT_REVIEW")],
        source_rows=[],
    )

    assert rows[0]["health_status"] == "yellow"
    assert rows[0]["repair_track"] == "edge_quality_review"
    assert rows[0]["liquidity_reviewed"] == "warn"


def test_thin_base_city_requires_onboarding_pack(monkeypatch) -> None:
    monkeypatch.setattr(health_audit, "path_exists", lambda _path: False)
    rows = build_health_rows(
        board_rows=[
            _board(
                "KATL",
                "thin_base",
                forward_days="0",
                remaining="7",
                source="missing_closeout_proof",
                block_reason="closeout/source proof is insufficient",
            ),
        ],
        audit_rows=[
            _audit(
                "KATL",
                daily_rows="25",
                forecast_error_rows="24",
                runtime_snapshot_days="0",
                closeout="not_required_for_current_audit",
                issues="thin_forecast_error_memory",
            ),
        ],
        promotion_rows=[_promotion("KATL", "BLOCK_SOURCE_PROOF")],
        source_rows=[{"icao": "KATL", "topology_status": "vanished_or_404", "open_child_market_count": "0"}],
    )

    assert rows[0]["health_status"] == "red"
    assert rows[0]["repair_track"] == "thin_base_onboarding_pack"
    for gate in ("history_ok", "closeout_proof_ok", "forward_snapshots_ok", "shadow_journal_ok"):
        assert gate in rows[0]["missing_gates"]


def test_promotion_review_city_is_yellow_until_manual_liquidity_review(monkeypatch) -> None:
    monkeypatch.setattr(health_audit, "path_exists", lambda _path: True)
    rows = build_health_rows(
        board_rows=[
            _board("KLAX", "promotion_review", forward_days="14"),
        ],
        audit_rows=[
            _audit("KLAX", runtime_snapshot_days="14"),
        ],
        promotion_rows=[_promotion("KLAX", "PROMOTION_REVIEW")],
        source_rows=[{"icao": "KLAX", "topology_status": "quote_rows_present", "open_child_market_count": "7"}],
    )

    assert rows[0]["health_status"] == "yellow"
    assert rows[0]["repair_track"] == "manual_promotion_review"
    assert rows[0]["missing_gates"] == "liquidity_reviewed"
