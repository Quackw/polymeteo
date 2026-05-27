from __future__ import annotations

from scripts import run_city_a_class_program as program

build_program_rows = program.build_program_rows
program_lane_for = program.program_lane_for
rating_for = program.rating_for


def _health(
    icao: str,
    lane: str,
    health_status: str,
    *,
    missing: str = "",
    repair_track: str = "test_track",
) -> dict[str, str]:
    return {
        "icao": icao,
        "city": icao,
        "lane": lane,
        "health_status": health_status,
        "repair_track": repair_track,
        "missing_gates": missing,
        "next_action": "test action",
    }


def _board(
    icao: str,
    lane: str,
    *,
    forward: str = "14",
    remaining: str = "0",
) -> dict[str, str]:
    return {
        "icao": icao,
        "city": icao,
        "lane": lane,
        "forward_snapshot_days": forward,
        "remaining_forward_days": remaining,
    }


def test_rating_and_program_lane_for_trade_ready_city() -> None:
    health = _health("EPWA", "trade_ready", "green")
    board = _board("EPWA", "trade_ready")

    assert rating_for(health, board) == "A"
    assert program_lane_for(health, board) == "A_STABILIZE"


def test_rating_and_program_lane_for_source_blocked_city() -> None:
    health = _health("ZGSZ", "closeout_blocked", "red", missing="closeout_proof_ok")
    board = _board("ZGSZ", "closeout_blocked")

    assert rating_for(health, board) == "D"
    assert program_lane_for(health, board) == "SOURCE_TO_C"


def test_program_rows_put_promotion_before_forward_repair_after_source_blocks() -> None:
    rows = build_program_rows(
        health_rows=[
            _health("KLAX", "promotion_review", "yellow", missing="liquidity_reviewed"),
            _health("KATL", "weak_edge", "yellow", missing="forward_snapshots_ok"),
            _health("ZGSZ", "closeout_blocked", "red", missing="closeout_proof_ok"),
        ],
        board_rows=[
            _board("KLAX", "promotion_review"),
            _board("KATL", "weak_edge", forward="1", remaining="6"),
            _board("ZGSZ", "closeout_blocked"),
        ],
        source_rca_rows=[{"icao": "ZGSZ", "verdict": "hard_source_block"}],
        external_proof_rows=[{"icao": "ZGSZ", "proof_verdict": "hard_source_block"}],
    )

    assert [row["icao"] for row in rows] == ["ZGSZ", "KLAX", "KATL"]
    assert rows[0]["a_class_blocker"] == "source_closeout_proof:hard_source_block"
    assert rows[1]["rating"] == "B"
    assert rows[2]["program_lane"] == "FORWARD_TO_B"


def test_support_only_city_is_explicit_product_decision_not_broken_city() -> None:
    rows = build_program_rows(
        health_rows=[_health("EGLC", "support_only", "yellow", missing="readiness_passport_ok")],
        board_rows=[_board("EGLC", "support_only")],
        source_rca_rows=[],
        external_proof_rows=[],
    )

    assert rows[0]["rating"] == "S"
    assert rows[0]["program_lane"] == "SUPPORT_DECISION"
    assert rows[0]["a_class_blocker"] == "product_risk_decision"


def test_snapshot_mode_protects_detached_worktree_from_empty_data_refresh(tmp_path, monkeypatch) -> None:
    report_paths = []
    for name in ("health.csv", "board.csv", "rca.csv", "proof.csv"):
        path = tmp_path / name
        path.write_text("ready\n", encoding="utf-8")
        report_paths.append(path)
    empty_data = tmp_path / "empty-data"
    empty_data.mkdir()

    monkeypatch.setattr(program, "SNAPSHOT_REQUIRED_REPORTS", report_paths)
    monkeypatch.setattr(program, "DATA_SENTINELS", [empty_data / "missing.jsonl", empty_data / "missing-dir"])

    assert program.should_use_snapshot_mode() is True


def test_snapshot_mode_does_not_skip_refresh_when_data_is_present(tmp_path, monkeypatch) -> None:
    report_paths = []
    for name in ("health.csv", "board.csv", "rca.csv", "proof.csv"):
        path = tmp_path / name
        path.write_text("ready\n", encoding="utf-8")
        report_paths.append(path)
    data_path = tmp_path / "source_closeout_audit.jsonl"
    data_path.write_text("{}\n", encoding="utf-8")

    monkeypatch.setattr(program, "SNAPSHOT_REQUIRED_REPORTS", report_paths)
    monkeypatch.setattr(program, "DATA_SENTINELS", [data_path])

    assert program.should_use_snapshot_mode() is False
