from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_system_puzzle_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_system_puzzle_audit_flags_cross_report_mismatches(tmp_path: Path) -> None:
    analysis = tmp_path / "reports" / "analysis"
    write_json(analysis / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "topology_age_sec": 5}})
    write_json(analysis / "polymarket_settlement_source_audit.json", {"summary": {"rows": 90, "matches": 90, "mismatches": 0}})
    write_json(
        analysis / "source_response_integrity_audit.json",
        {"summary": {"active_polymarket_cities": 45, "runtime_age_min": 1, "actual_bucket_not_scanned": 0, "status_counts": {"warning": 45}}},
    )
    write_json(analysis / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "cities": 50}, "rows": [{"icao": "KDEN"}]})
    write_json(analysis / "city_upgrade_path.json", {"summary": {"cities": 50}})
    write_json(analysis / "live_pool_builder.json", {"summary": {"active_market_cities": 45, "cities": 45, "auto_live_allowed": 1}})
    write_json(analysis / "thermal_core_upper_no_micro_live_corridor.json", {"status": "ready_manual_only"})
    write_json(analysis / "polymeteo_2_0_auto_bot.json", {"summary": {"inactive_market_rows_filtered": 1}})
    write_json(analysis / "strategy_registry_status.json", {"summary": {"live_ready": 0}})
    write_json(analysis / "thermal_core_hard_source_drilldown.json", {"summary": {"blocks_other_cities": False}})

    payload = build_payload(analysis_dir=analysis, repo_root=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    codes = {row["code"] for row in payload["issues"]}
    assert "active_city_count_mismatch" in codes
    assert "legacy_city_leak:passport" in codes
    assert "live_pool_corridor_state_mismatch" in codes
    assert "inactive_rows_filtered_before_auto_bot" in codes
    assert payload["summary"]["highest_severity"] == "high"


def test_system_puzzle_audit_clean_core_reports(tmp_path: Path) -> None:
    analysis = tmp_path / "reports" / "analysis"
    write_json(analysis / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "topology_age_sec": 5}})
    write_json(analysis / "polymarket_settlement_source_audit.json", {"summary": {"rows": 90, "matches": 90, "mismatches": 0, "missing": 0}})
    write_json(
        analysis / "source_response_integrity_audit.json",
        {"summary": {"active_polymarket_cities": 45, "runtime_age_min": 1, "actual_bucket_not_scanned": 0, "status_counts": {"warning": 45}}},
    )
    write_json(analysis / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "cities": 45}, "rows": []})
    write_json(analysis / "city_upgrade_path.json", {"summary": {"cities": 45}})
    write_json(analysis / "live_pool_builder.json", {"summary": {"active_market_cities": 45, "cities": 45, "auto_live_allowed": 0}})
    write_json(analysis / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked"})
    write_json(analysis / "polymeteo_2_0_auto_bot.json", {"summary": {"inactive_market_rows_filtered": 0}})
    write_json(analysis / "strategy_registry_status.json", {"summary": {"live_ready": 1}})
    write_json(analysis / "thermal_core_hard_source_drilldown.json", {"summary": {"blocks_other_cities": False}})

    payload = build_payload(analysis_dir=analysis, repo_root=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["issues"] == 0
    assert payload["summary"]["highest_severity"] == "ok"


def test_system_puzzle_audit_marks_no_live_ready_as_info_when_rehearsal_exists(tmp_path: Path) -> None:
    analysis = tmp_path / "reports" / "analysis"
    write_json(analysis / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "topology_age_sec": 5}})
    write_json(analysis / "polymarket_settlement_source_audit.json", {"summary": {"rows": 90, "matches": 90, "mismatches": 0, "missing": 0}})
    write_json(
        analysis / "source_response_integrity_audit.json",
        {"summary": {"active_polymarket_cities": 45, "runtime_age_min": 1, "actual_bucket_not_scanned": 0, "status_counts": {"warning": 45}}},
    )
    write_json(analysis / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "cities": 45}, "rows": []})
    write_json(analysis / "city_upgrade_path.json", {"summary": {"cities": 45}})
    write_json(analysis / "live_pool_builder.json", {"summary": {"active_market_cities": 45, "cities": 45, "auto_live_allowed": 0}})
    write_json(analysis / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked"})
    write_json(analysis / "polymeteo_2_0_auto_bot.json", {"summary": {"inactive_market_rows_filtered": 0}})
    write_json(analysis / "strategy_registry_status.json", {"summary": {"live_ready": 0, "paper_live_rehearsal": 2, "paper_live_rehearsal_pairs": 10}})
    write_json(analysis / "thermal_core_hard_source_drilldown.json", {"summary": {"blocks_other_cities": False}})

    payload = build_payload(analysis_dir=analysis, repo_root=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["highest_severity"] == "info"
    assert payload["issues"][0]["code"] == "no_live_ready_strategy_yet"


def test_system_puzzle_audit_marks_isolated_source_critical_as_warning(tmp_path: Path) -> None:
    analysis = tmp_path / "reports" / "analysis"
    write_json(analysis / "polymarket_connection_hub.json", {"health": {"status": "ok", "quote_city_count": 45, "topology_age_sec": 5}})
    write_json(analysis / "polymarket_settlement_source_audit.json", {"summary": {"rows": 90, "matches": 90, "mismatches": 0, "missing": 0}})
    write_json(
        analysis / "source_response_integrity_audit.json",
        {"summary": {"active_polymarket_cities": 45, "runtime_age_min": 1, "actual_bucket_not_scanned": 0, "status_counts": {"critical": 2, "warning": 43}}},
    )
    write_json(analysis / "city_passport_matrix.json", {"summary": {"active_market_cities": 45, "cities": 45}, "rows": []})
    write_json(analysis / "city_upgrade_path.json", {"summary": {"cities": 45}})
    write_json(analysis / "live_pool_builder.json", {"summary": {"active_market_cities": 45, "cities": 45, "auto_live_allowed": 0}})
    write_json(analysis / "thermal_core_upper_no_micro_live_corridor.json", {"status": "blocked"})
    write_json(analysis / "polymeteo_2_0_auto_bot.json", {"summary": {"inactive_market_rows_filtered": 0}})
    write_json(analysis / "strategy_registry_status.json", {"summary": {"live_ready": 1}})
    write_json(analysis / "thermal_core_hard_source_drilldown.json", {"summary": {"blocks_other_cities": False, "hard_source_city_count": 2}})

    payload = build_payload(analysis_dir=analysis, repo_root=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["highest_severity"] == "warning"
    assert payload["issues"][0]["code"] == "source_critical_rows_isolated"
