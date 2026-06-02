from __future__ import annotations

import json
from pathlib import Path

from scripts.city_money_readiness_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_board_promotes_city_money_status_from_ladder(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    queue = tmp_path / "queue.json"
    pre = tmp_path / "pre.json"
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    hard = tmp_path / "hard.json"
    unblock = tmp_path / "unblock.json"
    repair = tmp_path / "repair.json"
    write_json(passport, {"rows": [{"icao": "ZUCK", "city": "Chongqing", "rating": "C", "readiness": "watch_shadow"}]})
    write_json(source, {"rows": [{"icao": "ZUCK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(queue, {"rows": [{"icao": "ZUCK", "outcome": "helicopter", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "bucket_c": 25, "entry_price_used": 0.1, "max_future_price": 0.9}]})
    write_json(pre, {"rows": []})
    write_json(ladder, {"rows": [{"icao": "ZUCK", "ladder": "manual_micro_ready", "score": 97, "strategy": "printed_bucket_market_lag_v2", "side": "YES", "sample_bucket_c": 25, "best_entry": 0.1, "paper_pnl_usd": 7.5, "blockers": []}]})
    write_json(forward, {"rows": []})
    write_json(hard, {"rows": []})
    write_json(unblock, {"rows": []})
    write_json(repair, {"rows": []})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        queue_json=queue,
        pre_helicopter_json=pre,
        money_ladder_json=ladder,
        forward_json=forward,
        hard_source_json=hard,
        unblock_json=unblock,
        repair_progress_json=repair,
    )

    row = payload["rows"][0]
    assert row["icao"] == "ZUCK"
    assert row["money_status"] == "manual_micro_ready"
    assert row["helicopters"] == 1
    assert payload["summary"]["manual_or_better"] == 1


def test_board_marks_explicit_d_group_as_blocked_repair(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    empty = tmp_path / "empty.json"
    hard = tmp_path / "hard.json"
    write_json(passport, {"rows": [{"icao": "RKPK", "city": "Busan", "rating": "C", "readiness": "watch_shadow"}]})
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(empty, {"rows": []})
    write_json(hard, {"rows": [{"icao": "RKPK", "hard_source_live_blocked": True, "operator_action": "P0 repair source before money"}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
        forward_json=empty,
        hard_source_json=hard,
        unblock_json=empty,
        repair_progress_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "RKPK")
    assert row["d_group"] is True
    assert row["money_status"] == "blocked_repair"
    assert row["repair_lane"] == "hard_source_repair"
    assert row["repair_action"] == "P0 repair source before money"


def test_board_does_not_include_legacy_d_group_without_current_evidence(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    write_json(empty, {"rows": []})

    payload = build_payload(
        passport_json=empty,
        source_json=empty,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
        forward_json=empty,
        hard_source_json=empty,
        unblock_json=empty,
        repair_progress_json=empty,
    )

    assert payload["summary"]["d_group_count"] == 0
    assert payload["summary"]["d_group_icaos"] == []


def test_board_marks_current_runtime_repair_progress_as_blocked(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    empty = tmp_path / "empty.json"
    repair = tmp_path / "repair.json"
    write_json(passport, {"rows": [{"icao": "FACT", "city": "Cape Town", "rating": "C", "readiness": "watch_shadow"}]})
    write_json(source, {"rows": [{"icao": "FACT", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(empty, {"rows": []})
    write_json(
        repair,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "consecutive_pass": 0,
                    "required_clean_samples": 3,
                    "sample_blockers": ["runtime_grade_not_AB"],
                }
            ]
        },
    )

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
        forward_json=empty,
        hard_source_json=empty,
        unblock_json=empty,
        repair_progress_json=repair,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "FACT")
    assert row["d_group"] is True
    assert row["money_status"] == "blocked_repair"
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert "runtime_grade_not_AB" in row["blockers"]


def test_board_ignores_legacy_hard_source_rows_for_non_p0_d_group(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    empty = tmp_path / "empty.json"
    hard = tmp_path / "hard.json"
    write_json(passport, {"rows": [{"icao": "ZSPD", "city": "Shanghai", "rating": "C", "readiness": "watch_shadow"}]})
    write_json(source, {"rows": [{"icao": "ZSPD", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(empty, {"rows": []})
    write_json(hard, {"rows": [{"icao": "ZSPD", "operator_action": "legacy hard-source advisory"}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        queue_json=empty,
        pre_helicopter_json=empty,
        money_ladder_json=empty,
        forward_json=empty,
        hard_source_json=hard,
        unblock_json=empty,
        repair_progress_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "ZSPD")
    assert row["repair_lane"] == ""
    assert "hard_source_live_blocked" not in row["blockers"]
