from __future__ import annotations

import json
from pathlib import Path

from scripts.all_city_simulation_coverage_board import build_payload


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def empty(path: Path) -> Path:
    return write_json(path, {"summary": {}, "rows": []})


def test_coverage_board_marks_money_pipeline_city_as_covered(tmp_path: Path) -> None:
    passport = write_json(
        tmp_path / "passport.json",
        {
            "summary": {},
            "rows": [
                {
                    "icao": "NZWN",
                    "city": "Wellington",
                    "rating": "C",
                    "readiness": "watch_shadow",
                    "router_strategy": "printed_bucket_market_lag_v2",
                }
            ],
        },
    )
    money = write_json(
        tmp_path / "money.json",
        {"rows": [{"icao": "NZWN", "action": "manual_package_review", "strategy": "printed_bucket_market_lag_v2", "score": 99}]},
    )
    queue = write_json(tmp_path / "queue.json", {"rows": [{"icao": "NZWN", "outcome": "helicopter"}]})
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        passport_json=passport,
        city_topic_json=e,
        repair_pipeline_json=e,
        money_action_json=money,
        watch_queue_json=queue,
        helicopter_matrix_json=e,
        entry_sim_json=e,
        pre_heli_json=e,
        pre_signal_journal_json=e,
        paper_order_sim_json=e,
        bucket_flip_sim_json=e,
        upper_no_corridor_json=e,
    )

    assert payload["summary"]["active_cities"] == 1
    assert payload["summary"]["covered_for_simulation"] == 1
    assert payload["summary"]["simulation_gaps"] == 0
    assert payload["rows"][0]["simulation_lane"] == "money_promotion_simulation"
    assert payload["rows"][0]["coverage_status"] == "covered_money_pipeline"


def test_coverage_board_keeps_repair_city_inside_shadow_analysis(tmp_path: Path) -> None:
    passport = write_json(
        tmp_path / "passport.json",
        {
            "summary": {},
            "rows": [
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "rating": "D",
                    "readiness": "degraded_or_blocked",
                    "router_strategy": "printed_bucket_market_lag_v2",
                }
            ],
        },
    )
    repair = write_json(
        tmp_path / "repair.json",
        {"rows": [{"icao": "OPKC", "lane": "d_to_c_repair", "next_action": "collect fresh actual samples"}]},
    )
    topic = write_json(tmp_path / "topic.json", {"rows": [{"icao": "OPKC", "phase": "runtime_repair"}]})
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        passport_json=passport,
        city_topic_json=topic,
        repair_pipeline_json=repair,
        money_action_json=e,
        watch_queue_json=e,
        helicopter_matrix_json=e,
        entry_sim_json=e,
        pre_heli_json=e,
        pre_signal_journal_json=e,
        paper_order_sim_json=e,
        bucket_flip_sim_json=e,
        upper_no_corridor_json=e,
    )

    row = payload["rows"][0]
    assert payload["summary"]["covered_for_simulation"] == 1
    assert row["simulation_lane"] == "repair_shadow_simulation"
    assert row["coverage_status"] == "covered_repair_shadow"
    assert row["next_action"] == "collect fresh actual samples"


def test_coverage_board_flags_city_without_strategy_as_gap(tmp_path: Path) -> None:
    passport = write_json(
        tmp_path / "passport.json",
        {
            "summary": {},
            "rows": [
                {
                    "icao": "TEST",
                    "city": "Test City",
                    "rating": "C",
                    "readiness": "watch_shadow",
                    "router_strategy": "none",
                }
            ],
        },
    )
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        passport_json=passport,
        city_topic_json=e,
        repair_pipeline_json=e,
        money_action_json=e,
        watch_queue_json=e,
        helicopter_matrix_json=e,
        entry_sim_json=e,
        pre_heli_json=e,
        pre_signal_journal_json=e,
        paper_order_sim_json=e,
        bucket_flip_sim_json=e,
        upper_no_corridor_json=e,
    )

    assert payload["summary"]["coverage_complete"] is False
    assert payload["summary"]["gap_icaos"] == ["TEST"]
    assert payload["rows"][0]["coverage_status"] == "gap_no_strategy"


def test_coverage_board_archives_excluded_without_working_row(tmp_path: Path) -> None:
    passport = write_json(tmp_path / "passport.json", {"summary": {}, "rows": []})
    repair = write_json(
        tmp_path / "repair.json",
        {
            "summary": {
                "excluded_archive": [
                    {
                        "icao": "EDDB",
                        "city": "Berlin",
                        "reason": "missing_active_polymarket_contract_or_settlement_source",
                    }
                ]
            },
            "rows": [],
        },
    )
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        passport_json=passport,
        city_topic_json=e,
        repair_pipeline_json=repair,
        money_action_json=e,
        watch_queue_json=e,
        helicopter_matrix_json=e,
        entry_sim_json=e,
        pre_heli_json=e,
        pre_signal_journal_json=e,
        paper_order_sim_json=e,
        bucket_flip_sim_json=e,
        upper_no_corridor_json=e,
    )

    assert payload["summary"]["active_cities"] == 0
    assert payload["summary"]["total_rows_including_excluded"] == 0
    assert payload["summary"]["excluded_archive_count"] == 1
    assert payload["summary"]["excluded_archive"][0]["icao"] == "EDDB"
    assert payload["rows"] == []
