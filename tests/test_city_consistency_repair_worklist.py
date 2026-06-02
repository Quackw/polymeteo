from __future__ import annotations

import json
from pathlib import Path

from scripts.city_consistency_repair_worklist import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_consistency_worklist_marks_hard_source_p0(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "RKPK", "city": "Busan", "rating": "D", "hub_quote_rows": 22, "router_strategy": "post_peak_upper_NO"}]})
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(hard, {"rows": [{"icao": "RKPK", "live_verdict": "live_blocked"}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        source_response_json=e,
        topology_json=e,
        live_pool_json=e,
        money_board_json=e,
        d_group_json=e,
        hard_source_json=hard,
        pre_json=e,
        queue_json=e,
    )

    row = payload["rows"][0]
    assert row["lane"] == "hard_source_repair"
    assert row["priority"] == "P0"
    assert "thermal_core_hard_source_drilldown.py" in row["runner_command"]
    assert "source_conflict_sensitivity_audit.py" in row["runner_command"]
    assert "hard_source_icaos" in row["promotion_rule"]
    assert "RKPK" in payload["summary"]["p0_icaos"]


def test_consistency_worklist_does_not_promote_non_p0_hard_source_to_p0(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    d_group = tmp_path / "d_group.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "ZSPD", "city": "Shanghai", "rating": "D", "hub_quote_rows": 22, "router_strategy": "printed_bucket_market_lag_v2"}]})
    write_json(source, {"rows": [{"icao": "ZSPD", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(hard, {"rows": [{"icao": "ZSPD"}]})
    write_json(d_group, {"rows": [{"icao": "ZSPD", "repair_lane": "watch_repair"}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        source_response_json=e,
        topology_json=e,
        live_pool_json=e,
        money_board_json=e,
        d_group_json=d_group,
        hard_source_json=hard,
        pre_json=e,
        queue_json=e,
    )

    row = payload["rows"][0]
    assert row["lane"] == "d_group_repair"
    assert row["priority"] == "P1"
    assert "ZSPD" not in payload["summary"]["p0_icaos"]


def test_consistency_worklist_marks_router_none_for_strategy_assignment(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "CYYZ", "city": "Toronto", "rating": "C", "hub_quote_rows": 22, "router_strategy": "none"}]})
    write_json(source, {"rows": [{"icao": "CYYZ", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        source_response_json=e,
        topology_json=e,
        live_pool_json=e,
        money_board_json=e,
        d_group_json=e,
        hard_source_json=e,
        pre_json=e,
        queue_json=e,
    )

    row = payload["rows"][0]
    assert row["lane"] == "strategy_assignment"
    assert row["target"] == "C/watch with selected strategy"
    assert "thermal_core_strategy_router.py" in row["runner_command"]
    assert "router_strategy" in row["promotion_rule"]
    assert "CYYZ" in payload["summary"]["strategy_assignment_icaos"]


def test_consistency_worklist_marks_manual_candidate_ready_watch(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    money = tmp_path / "money.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"rows": [{"icao": "ZUCK", "city": "Chongqing", "rating": "C", "hub_quote_rows": 22, "router_strategy": "printed_bucket_market_lag"}]})
    write_json(source, {"rows": [{"icao": "ZUCK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(money, {"rows": [{"icao": "ZUCK", "money_status": "manual_micro_ready", "money_score": 97}]})

    payload = build_payload(
        passport_json=passport,
        source_json=source,
        source_response_json=e,
        topology_json=e,
        live_pool_json=e,
        money_board_json=money,
        d_group_json=e,
        hard_source_json=e,
        pre_json=e,
        queue_json=e,
    )

    row = payload["rows"][0]
    assert row["lane"] == "ready_watch"
    assert row["priority"] == "P3"
    assert row["operator_scope"] == "normal monitoring"
