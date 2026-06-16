from __future__ import annotations

import json
from pathlib import Path

from scripts import bucket_flip_quote_capture_repair_board as bucket_board
from scripts import signal_quality_execution_board as signal_board
from scripts import source_quality_execution_board as source_board
from scripts import strategy_quality_execution_board as strategy_board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_bucket_flip_quote_capture_repair_board_is_read_only_with_empty_inputs(tmp_path: Path, monkeypatch) -> None:
    exit_json = tmp_path / "exit.json"
    snapshots = tmp_path / "snapshots.jsonl"
    cache_json = tmp_path / "cache.json"
    topology_json = tmp_path / "topology.json"
    write_json(exit_json, {"rows": []})
    snapshots.write_text("", encoding="utf-8")
    write_json(cache_json, {"rows": []})
    write_json(topology_json, {"rows": []})
    monkeypatch.setattr(bucket_board, "EXIT_MONITOR_JSON", exit_json)
    monkeypatch.setattr(bucket_board, "QUOTE_SNAPSHOTS_JSONL", snapshots)
    monkeypatch.setattr(bucket_board, "CONNECTION_QUOTE_CACHE_JSON", cache_json)
    monkeypatch.setattr(bucket_board, "TOPOLOGY_JSON", topology_json)

    payload = bucket_board.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["read_only"] is True
    assert payload["real_orders_sent"] == 0
    assert payload["summary"]["missing_keys"] == 0


def test_signal_quality_execution_board_classifies_forward_clean_candidate(tmp_path: Path, monkeypatch) -> None:
    pre_json = tmp_path / "pre.json"
    forward_json = tmp_path / "forward.json"
    write_json(
        pre_json,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 28,
                    "score": 90,
                    "verdict": "pre_helicopter_rehearsal_candidate",
                }
            ]
        },
    )
    write_json(forward_json, {"rows": [{"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "status": "forward_clean"}]})
    monkeypatch.setattr(signal_board, "PRE_JSON", pre_json)
    monkeypatch.setattr(signal_board, "FORWARD_JSON", forward_json)

    payload = signal_board.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["read_only"] is True
    assert payload["real_orders_sent"] == 0
    assert payload["summary"]["forward_clean_candidates"] == 1
    assert payload["rows"][0]["action"] == "forward_clean_candidate"


def test_source_quality_execution_board_surfaces_runtime_grade_repair(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "sample_blockers": ["runtime_grade_not_AB"],
                }
            ]
        },
    )
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["read_only"] is True
    assert payload["real_orders_sent"] == 0
    assert payload["summary"]["still_blocked"] == 1
    assert payload["rows"][0]["action"] == "repair_runtime_grade"


def test_source_quality_execution_board_prefers_weather_brain_source_context_action(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "sample_blockers": ["runtime_grade_not_AB", "stale_or_weak_issue_still_present"],
                }
            ]
        },
    )
    write_json(
        worklist_json,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "issues": ["preview_blocked", "source_conflict", "weak_source_grade_D_live_block"],
                    "weather_brain_next_action": "restore or confirm missing TAF context before strong candidate promotion",
                }
            ]
        },
    )
    write_json(tail_json, {"rows": []})
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    assert payload["rows"][0]["action"] == "repair_source_context_then_grade"
    assert payload["rows"][0]["action_detail"] == "restore or confirm missing TAF context before strong candidate promotion"
    assert payload["summary"]["top_repairs"][0]["icao"] == "KATL"
    assert payload["rows"][0]["priority"] == "P1"


def test_source_quality_execution_board_keeps_source_c_evidence_upgrade_consistent(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "repair_status": "still_blocked",
                    "repair_lane": "source_c_evidence_upgrade",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                }
            ]
        },
    )
    write_json(
        worklist_json,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "next_action": "source_c_evidence_upgrade: use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
                    "weather_brain_next_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
                }
            ]
        },
    )
    write_json(tail_json, {"rows": []})
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["action"] == "source_c_evidence_upgrade"
    assert row["action_detail"] == "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"
    assert row["priority"] == "P2"


def test_source_quality_execution_board_downgrades_clear_to_watch_and_monitor_rows(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "sample_blockers": [],
                },
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "sample_blockers": [],
                },
            ]
        },
    )
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    priorities = {row["icao"]: row["priority"] for row in payload["rows"]}
    assert priorities["KBKF"] == "P2"
    assert priorities["SBGR"] == "P2"


def test_strategy_quality_execution_board_surfaces_quote_capture_repair(tmp_path: Path, monkeypatch) -> None:
    bridge_json = tmp_path / "bridge.json"
    registry_json = tmp_path / "registry.json"
    write_json(
        bridge_json,
        {
            "rows": [
                {
                    "strategy": "bucket_flip_printed_YES",
                    "bridge_action": "repair_live_quote_capture",
                    "fresh_missing_quote_rows": 2,
                    "closed": 10,
                }
            ]
        },
    )
    write_json(registry_json, {"rows": [{"family": "yes_lag", "status": "paper_live_rehearsal"}]})
    monkeypatch.setattr(strategy_board, "BRIDGE_JSON", bridge_json)
    monkeypatch.setattr(strategy_board, "REGISTRY_JSON", registry_json)

    payload = strategy_board.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["read_only"] is True
    assert payload["real_orders_sent"] == 0
    assert payload["summary"]["fresh_missing_quote_rows"] == 2
    assert payload["rows"][0]["action"] == "repair_live_quote_capture"
