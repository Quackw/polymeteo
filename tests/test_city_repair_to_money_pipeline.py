from __future__ import annotations

import json
from pathlib import Path

from scripts.city_repair_to_money_pipeline import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_pipeline_keeps_rkpk_in_p0_hard_source(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    consistency = tmp_path / "consistency.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "RKPK", "city": "Busan", "rating": "D", "router_strategy": "printed_bucket_market_lag_v2"}]})
    write_json(consistency, {"rows": [{"icao": "RKPK", "lane": "hard_source_repair", "issues": ["hard_source_live_blocked"]}]})
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        passport_json=passport,
        consistency_json=consistency,
        d_group_json=e,
        assignment_json=e,
        money_board_json=e,
        money_ladder_json=e,
        queue_json=e,
        pre_json=e,
        topology_json=e,
        source_json=source,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "RKPK")
    assert row["lane"] == "p0_hard_source"
    assert row["money_allowed"] is False
    assert "RKPK" in payload["summary"]["p0_hard_source_icaos"]


def test_pipeline_marks_d_group_as_d_to_c_repair(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    d_group = tmp_path / "d_group.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "OPKC", "city": "Karachi", "rating": "D", "router_strategy": "post_peak_upper_NO"}]})
    write_json(d_group, {"rows": [{"icao": "OPKC", "repair_lane": "source_history_backfill"}]})

    payload = build_payload(
        passport_json=passport,
        consistency_json=e,
        d_group_json=d_group,
        assignment_json=e,
        money_board_json=e,
        money_ladder_json=e,
        queue_json=e,
        pre_json=e,
        topology_json=e,
        source_json=e,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "OPKC")
    assert row["lane"] == "d_to_c_repair"
    assert row["money_allowed"] is False
    assert "OPKC" in payload["summary"]["d_to_c_repair_icaos"]


def test_pipeline_tracks_high_confidence_assignment_evidence(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    assignment = tmp_path / "assignment.json"
    queue = tmp_path / "queue.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "KMIA", "city": "Miami", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"}]})
    write_json(assignment, {"rows": [{"icao": "KMIA", "suggested_strategy": "printed_bucket_market_lag_v2", "assignment_confidence": "high", "assignment_score": 612}]})
    write_json(queue, {"rows": [{"icao": "KMIA", "outcome": "helicopter"}]})

    payload = build_payload(
        passport_json=passport,
        consistency_json=e,
        d_group_json=e,
        assignment_json=assignment,
        money_board_json=e,
        money_ladder_json=e,
        queue_json=queue,
        pre_json=e,
        topology_json=e,
        source_json=e,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KMIA")
    assert row["lane"] == "high_confidence_evidence"
    assert row["helicopters"] == 1
    assert "KMIA" in payload["summary"]["high_confidence_evidence_icaos"]


def test_pipeline_builds_top3_money_shortlist(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    board = tmp_path / "board.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {
            "rows": [
                {"icao": "ZUCK", "city": "Chongqing", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"},
                {"icao": "KLGA", "city": "New York", "rating": "B", "router_strategy": "post_peak_upper_NO"},
            ]
        },
    )
    write_json(
        board,
        {
            "rows": [
                {"icao": "ZUCK", "money_status": "paper_live_rehearsal", "money_score": 86, "money_strategy": "printed_bucket_market_lag_v2"},
                {"icao": "KLGA", "money_status": "manual_micro_ready", "money_score": 91, "money_strategy": "post_peak_upper_NO"},
            ]
        },
    )

    payload = build_payload(
        passport_json=passport,
        consistency_json=e,
        d_group_json=e,
        assignment_json=e,
        money_board_json=board,
        money_ladder_json=e,
        queue_json=e,
        pre_json=e,
        topology_json=e,
        source_json=e,
    )

    top = payload["summary"]["top3_manual_micro_review"]
    assert [row["icao"] for row in top[:2]] == ["KLGA", "ZUCK"]
    assert "KLGA" in payload["summary"]["ready_watch_icaos"]


def test_pipeline_excludes_removed_or_missing_contract_city(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    topology = tmp_path / "topology.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "EDDB", "city": "Berlin", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"}]})
    write_json(topology, {"contract_missing_icaos": ["EDDB"]})

    payload = build_payload(
        passport_json=passport,
        consistency_json=e,
        d_group_json=e,
        assignment_json=e,
        money_board_json=e,
        money_ladder_json=e,
        queue_json=e,
        pre_json=e,
        topology_json=topology,
        source_json=e,
    )

    assert all(row["icao"] != "EDDB" for row in payload["rows"])
    archived = {row["icao"] for row in payload["summary"]["excluded_archive"]}
    assert payload["summary"]["excluded_archive_count"] == 4
    assert "EDDB" in archived
