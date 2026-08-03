from __future__ import annotations

import json
from pathlib import Path

from scripts.release_31_readiness_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_release_31_readiness_reports_ready_waiting_for_clean_trade(tmp_path: Path) -> None:
    write_json(tmp_path / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "quote_rows": 100, "topology_age_sec": 5}})
    write_json(tmp_path / "polymarket_settlement_source_audit.json", {"summary": {"rows": 48, "matches": 48, "event_missing": 0, "mismatches": 0, "needs_manual_review": 0}})
    write_json(tmp_path / "source_response_integrity_audit.json", {"summary": {"actual_bucket_not_scanned": 0, "status_counts": {"warning": 45}}})
    write_json(tmp_path / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "by_rating": {"B": 3, "C": 42}}})
    write_json(tmp_path / "live_pool_builder.json", {"summary": {"auto_live_allowed": 0, "shadow_only": 5, "watch_only": 40}})
    write_json(tmp_path / "polymeteo_2_0_auto_bot.json", {"summary": {"live_orders": 0, "selected": 0}})
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked", "summary": {"allowed_rows": 0, "blocked_rows": 3}, "rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"summary": {"rows": 2, "shadow_candidates": ["RJTT"], "soft_pre_signals": []}})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {"paper_pnl_usd": 12.3}})
    write_json(tmp_path / "strategy_registry_status.json", {"summary": {"live_ready": 0, "paper_live_rehearsal": 2, "paper_live_rehearsal_pairs": 10}})
    write_json(tmp_path / "thermal_core_trade_blocker_action_audit.json", {"summary": {"by_issue": {"price_too_expensive": 1}, "by_action_lane": {"wait_market": 1}}})
    write_json(tmp_path / "polymeteo_system_puzzle_audit.json", {"summary": {"highest_severity": "warning"}})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"summary": {"hard_source_city_count": 0, "blocks_other_cities": False}})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["readiness"] == "server_ready_waiting_for_clean_trade"
    assert payload["summary"]["hub_status"] == "ok"
    assert payload["summary"]["auto_live_allowed"] == 0
    assert payload["summary"]["settlement_mismatches"] == 0
    assert payload["summary"]["strategy_registry_paper_live_rehearsal"] == 2
    assert payload["summary"]["strategy_registry_paper_live_rehearsal_pairs"] == 10
    assert "no_live_ready_strategy_yet" in {item["code"] for item in payload["blockers"]}


def test_release_31_readiness_marks_critical_hub_or_settlement_blocker(tmp_path: Path) -> None:
    write_json(tmp_path / "polymarket_connection_hub.json", {"health": {"status": "stale", "topology_age_sec": 999}})
    write_json(tmp_path / "polymarket_settlement_source_audit.json", {"summary": {"rows": 48, "matches": 47, "event_missing": 0, "mismatches": 1, "needs_manual_review": 0}})
    write_json(tmp_path / "source_response_integrity_audit.json", {"summary": {"actual_bucket_not_scanned": 0, "status_counts": {}}})
    write_json(tmp_path / "city_passport_matrix.json", {"summary": {}})
    write_json(tmp_path / "live_pool_builder.json", {"summary": {"auto_live_allowed": 0}})
    write_json(tmp_path / "polymeteo_2_0_auto_bot.json", {"summary": {}})
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked", "summary": {}})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"summary": {}})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {}})
    write_json(tmp_path / "strategy_registry_status.json", {"summary": {"live_ready": 0}})
    write_json(tmp_path / "thermal_core_trade_blocker_action_audit.json", {"summary": {}})
    write_json(tmp_path / "polymeteo_system_puzzle_audit.json", {"summary": {}})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"summary": {"blocks_other_cities": True}})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["readiness"] == "controlled_live_blocked"
    assert payload["summary"]["critical_blockers"] >= 2
    codes = {item["code"] for item in payload["blockers"]}
    assert "hub_not_ok" in codes
    assert "settlement_not_clean" in codes


def test_release_31_readiness_does_not_global_block_isolated_source_cities(tmp_path: Path) -> None:
    write_json(tmp_path / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "quote_rows": 100, "topology_age_sec": 5}})
    write_json(tmp_path / "polymarket_settlement_source_audit.json", {"summary": {"rows": 48, "matches": 48, "event_missing": 0, "mismatches": 0, "needs_manual_review": 0}})
    write_json(tmp_path / "source_response_integrity_audit.json", {"summary": {"actual_bucket_not_scanned": 0, "status_counts": {"critical": 2, "warning": 43}}})
    write_json(tmp_path / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "by_rating": {"B": 2, "C": 40, "D": 3}}})
    write_json(tmp_path / "live_pool_builder.json", {"summary": {"auto_live_allowed": 0, "shadow_only": 20, "watch_only": 20}})
    write_json(tmp_path / "polymeteo_2_0_auto_bot.json", {"summary": {"live_orders": 0, "selected": 0}})
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked", "summary": {"allowed_rows": 0, "blocked_rows": 3}})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"summary": {"rows": 0}})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {}})
    write_json(tmp_path / "strategy_registry_status.json", {"summary": {"live_ready": 0}})
    write_json(tmp_path / "thermal_core_trade_blocker_action_audit.json", {"summary": {}})
    write_json(tmp_path / "polymeteo_system_puzzle_audit.json", {"summary": {"highest_severity": "critical"}})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"summary": {"hard_source_city_count": 2, "blocks_other_cities": False}})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["readiness"] == "server_ready_waiting_for_clean_trade"
    codes = {item["code"] for item in payload["blockers"]}
    assert "source_critical_isolated" in codes
    assert "source_critical" not in codes
    assert payload["summary"]["hard_source_blocks_other_cities"] is False
