from __future__ import annotations

import json
from pathlib import Path

from scripts.d_group_repair_worklist import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_worklist_keeps_all_explicit_d_group_cities(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    write_json(empty, {"rows": []})

    payload = build_payload(
        board_json=empty,
        source_json=empty,
        hard_source_json=empty,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
    )

    assert payload["summary"]["rows"] == 8
    assert {row["icao"] for row in payload["rows"]} == {"RKPK", "OPKC", "SBGR", "SAEZ", "ZHHH", "ZSPD", "KBKF", "MMMX"}
    assert all(row["target_rating"] == "C" for row in payload["rows"])


def test_worklist_marks_hard_source_as_p0(tmp_path: Path) -> None:
    board = tmp_path / "board.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    empty = tmp_path / "empty.json"
    write_json(board, {"rows": [{"icao": "RKPK", "city": "Busan", "rating": "D", "repair_lane": "hard_source_repair", "repair_action": "repair source"}]})
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(hard, {"rows": [{"icao": "RKPK", "live_verdict": "live_blocked", "operator_action": "P1 source mapping repair"}]})
    write_json(empty, {"rows": []})

    payload = build_payload(
        board_json=board,
        source_json=source,
        hard_source_json=hard,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "RKPK")
    assert row["priority"] == "P0"
    assert row["hard_source_live_blocked"] is True
    assert "not present in thermal_core_hard_source_drilldown rows" in row["exit_criteria_to_c"]


def test_worklist_keeps_non_p0_hard_source_in_watch_repair(tmp_path: Path) -> None:
    board = tmp_path / "board.json"
    hard = tmp_path / "hard.json"
    empty = tmp_path / "empty.json"
    write_json(empty, {"rows": []})
    write_json(board, {"rows": [{"icao": "ZSPD", "city": "Shanghai", "rating": "D", "repair_lane": "watch_repair"}]})
    write_json(hard, {"rows": [{"icao": "ZSPD", "operator_action": "legacy broad hard-source advisory"}]})

    payload = build_payload(
        board_json=board,
        source_json=empty,
        hard_source_json=hard,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "ZSPD")
    assert row["repair_lane"] == "watch_repair"
    assert row["priority"] == "P2"
    assert row["hard_source_live_blocked"] is False


def test_worklist_can_promote_watch_repair_to_c_after_evidence(tmp_path: Path) -> None:
    board = tmp_path / "board.json"
    source = tmp_path / "source.json"
    empty = tmp_path / "empty.json"
    write_json(board, {"rows": [{"icao": "KBKF", "city": "Denver", "rating": "D", "repair_lane": "watch_repair"}]})
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(empty, {"rows": []})

    payload = build_payload(
        board_json=board,
        source_json=source,
        hard_source_json=empty,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KBKF")
    assert row["priority"] == "P2"
    assert row["target_level"] == "C/watch after evidence check"
    assert "KBKF" in payload["summary"]["can_promote_to_c_after_evidence"]
