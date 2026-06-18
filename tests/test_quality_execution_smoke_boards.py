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
    assert payload["rows"][0]["next_action"] == "promote only after runtime source grade is A/B for required clean samples"
    assert "runtime_grade_not_AB" in payload["rows"][0]["closure_criterion"]
    assert "repair_status=still_blocked" in payload["rows"][0]["operator_decision_basis"]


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
    assert row["next_action"] == row["action_detail"]
    assert "strict-clean evidence is documented" in row["closure_criterion"]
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
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "monitor_ok",
                    "priority": "P2",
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
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert priorities["KBKF"] == "P2"
    assert priorities["SBGR"] == "P2"
    assert "KMIA" not in priorities
    assert payload["summary"]["runtime_repair_execution_rows"] == 2
    assert by_icao["SBGR"]["next_action"] == "collect required clean samples before money review"
    assert by_icao["SBGR"]["closure_criterion"] == "keep collecting clean samples until required threshold is met"
    assert by_icao["SBGR"]["immediate_operator_state"] == "collecting_clean_samples"
    assert by_icao["SBGR"]["read_only"] is True
    assert by_icao["SBGR"]["orders_sent"] == 0
    assert by_icao["SBGR"]["telegram_sent"] == 0
    assert by_icao["SBGR"]["risk_limits_changed"] is False
    assert by_icao["SBGR"]["live_flags_changed"] is False


def test_source_quality_execution_board_skips_active_rows_already_cleared_by_clearance_review(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "LTAC",
                    "city": "Ankara",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "B",
                    "sample_blockers": [],
                },
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "sample_blockers": [],
                },
            ]
        },
    )
    write_json(
        clearance_json,
        {
            "rows": [
                {
                    "icao": "LTAC",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "clearance_verdict": "clear_to_watch",
                    "row_scope": "active_repair_review",
                }
            ]
        },
    )
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    assert [row["icao"] for row in payload["rows"]] == ["RKSI"]
    assert payload["summary"]["cleared_from_execution_queue_icaos"] == ["LTAC"]
    assert payload["summary"]["ready_to_clear"] == 0


def test_source_quality_execution_board_does_not_fallback_to_cleared_drilldown_row(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"
    drilldown_json = tmp_path / "drilldown.json"
    write_json(
        progress_json,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "sample_blockers": [],
                    "consecutive_pass": 6,
                    "required_clean_samples": 6,
                }
            ]
        },
    )
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        clearance_json,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "clearance_verdict": "clear_to_watch",
                    "row_scope": "active_repair_review",
                }
            ]
        },
    )
    write_json(
        drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "FACT",
                        "city": "Cape Town",
                        "repair_queue": "source_preference_review",
                        "root_cause": "stale_observation",
                        "next_action": "keep collecting clean samples until required threshold",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_queue": "source_preference_review",
                    "root_cause": "stale_observation",
                    "next_action": "keep collecting clean samples until required threshold",
                }
            ],
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-17T10:14:34+00:00")

    assert payload["rows"] == []
    assert payload["summary"]["rows"] == 0
    assert payload["summary"]["cleared_from_execution_queue_icaos"] == ["FACT"]
    assert payload["summary"]["by_action"] == {}


def test_source_quality_execution_board_refreshes_canonical_runtime_repair_chain(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(progress_json, {"rows": [{"icao": "OLD1", "repair_status": "repair_ready_to_clear_to_watch"}]})
    write_json(worklist_json, {"rows": [{"icao": "OLD1"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    def fake_run_worklist(*, output_json=worklist_json, output_md=None, output_csv=None):
        payload = {"rows": [{"icao": "RKSI", "city": "Seoul", "issues": ["preview_blocked"]}]}
        write_json(output_json, payload)
        return payload

    def fake_run_progress(*, output_json=progress_json, output_md=None, output_csv=None):
        payload = {
            "rows": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                }
            ]
        }
        write_json(output_json, payload)
        return payload

    def fake_run_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_worklist", fake_run_worklist)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_progress", fake_run_progress)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_run_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    assert [row["icao"] for row in payload["rows"]] == ["RKSI"]
    assert payload["rows"][0]["row_scope"] == "runtime_repair_execution"
    assert payload["rows"][0]["immediate_operator_state"] == "collecting_clean_samples"
    assert payload["summary"]["by_action"] == {"monitor_clean_samples": 1}
    assert payload["summary"]["by_immediate_operator_state"] == {"collecting_clean_samples": 1}
    assert payload["summary"]["runtime_repair_execution_rows"] == 1
    assert payload["summary"]["source_drilldown_watch_followup_rows"] == 0


def test_source_quality_execution_board_does_not_recount_fresh_progress_artifact(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(
        progress_json,
        {
            "generated_at_utc": "2026-06-16T22:49:34+00:00",
            "rows": [
                {
                    "icao": "RCSS",
                    "city": "Taipei",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "sample_counted": True,
                    "duplicate_sample_suppressed": False,
                    "sample_window_state": "waiting_next_sample_window",
                    "last_counted_at_utc": "2026-06-16T22:49:34+00:00",
                    "next_sample_eligible_at_utc": "2026-06-16T23:04:34+00:00",
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                }
            ],
        },
    )
    write_json(worklist_json, {"rows": [{"icao": "RCSS"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    def fail_recount(*args, **kwargs):
        raise AssertionError("fresh progress should not be recounted")

    def fake_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_worklist", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_progress", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T22:49:40+00:00")

    row = payload["rows"][0]
    assert row["icao"] == "RCSS"
    assert row["sample_counted"] is True
    assert row["duplicate_sample_suppressed"] is False
    assert row["consecutive_pass"] == 3
    assert row["clean_samples_remaining"] == 3
    assert row["next_sample_eligible_at_utc"] == "2026-06-16T23:04:34+00:00"
    assert payload["summary"]["top_repairs"][0]["clean_samples_remaining"] == 3


def test_source_quality_execution_board_does_not_recount_before_next_sample_window(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(
        progress_json,
        {
            "generated_at_utc": "2026-06-16T22:49:34+00:00",
            "rows": [
                {
                    "icao": "RCSS",
                    "city": "Taipei",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "sample_counted": True,
                    "duplicate_sample_suppressed": False,
                    "last_counted_at_utc": "2026-06-16T22:49:34+00:00",
                    "next_sample_eligible_at_utc": "2026-06-16T23:04:34+00:00",
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                }
            ],
        },
    )
    write_json(worklist_json, {"rows": [{"icao": "RCSS"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    def fail_recount(*args, **kwargs):
        raise AssertionError("progress should not be recounted before next sample window")

    def fake_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_worklist", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_progress", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T22:51:17+00:00")

    row = payload["rows"][0]
    assert row["sample_counted"] is True
    assert row["duplicate_sample_suppressed"] is False
    assert row["sample_window_state"] == "waiting_next_sample_window"
    assert row["next_action"] == (
        "wait for next clean-sample window at 2026-06-16T23:04:34+00:00; "
        "then refresh source runtime progress"
    )
    assert row["consecutive_pass"] == 3


def test_source_quality_execution_board_waits_after_counted_current_sample(
    tmp_path: Path,
    monkeypatch,
) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(
        progress_json,
        {
            "generated_at_utc": "2026-06-17T01:52:40+00:00",
            "rows": [
                {
                    "icao": "RCSS",
                    "city": "Taipei",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "sample_counted": True,
                    "duplicate_sample_suppressed": False,
                    "sample_window_state": "counted_current_sample",
                    "last_counted_at_utc": "2026-06-17T01:52:40+00:00",
                    "next_sample_eligible_at_utc": "2026-06-17T02:07:40+00:00",
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                }
            ],
        },
    )
    write_json(worklist_json, {"rows": [{"icao": "RCSS"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    def fail_recount(*args, **kwargs):
        raise AssertionError("counted current sample should not be recounted")

    def fake_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_worklist", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_progress", fail_recount)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-17T01:55:01+00:00")

    row = payload["rows"][0]
    assert row["sample_window_state"] == "counted_current_sample"
    assert row["next_action"] == (
        "wait for next clean-sample window at 2026-06-17T02:07:40+00:00; "
        "then refresh source runtime progress"
    )


def test_source_quality_execution_board_marks_elapsed_sample_window_due(
    tmp_path: Path,
    monkeypatch,
) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(
        progress_json,
        {
            "generated_at_utc": "2026-06-17T01:52:40+00:00",
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "sample_counted": True,
                    "duplicate_sample_suppressed": False,
                    "sample_window_state": "waiting_next_sample_window",
                    "last_counted_at_utc": "2026-06-17T01:52:40+00:00",
                    "next_sample_eligible_at_utc": "2026-06-17T02:07:40+00:00",
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                }
            ],
        },
    )
    write_json(worklist_json, {"rows": [{"icao": "KBKF"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    def fake_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-17T02:08:01+00:00")

    row = payload["rows"][0]
    assert row["sample_window_state"] == "sample_window_due"
    assert row["next_action"] == "refresh source runtime progress now; next clean-sample window is due"


def test_source_quality_execution_board_refreshes_when_any_progress_row_is_eligible(
    tmp_path: Path,
    monkeypatch,
) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    clearance_json = tmp_path / "clearance.json"

    write_json(
        progress_json,
        {
            "generated_at_utc": "2026-06-16T22:54:01+00:00",
            "rows": [
                {
                    "icao": "RCSS",
                    "next_sample_eligible_at_utc": "2026-06-16T23:04:34+00:00",
                },
                {
                    "icao": "FACT",
                    "next_sample_eligible_at_utc": "2026-06-16T23:09:01+00:00",
                },
            ],
        },
    )
    write_json(worklist_json, {"rows": [{"icao": "RCSS"}]})
    write_json(clearance_json, {"rows": []})
    write_json(tail_json, {"rows": []})

    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "CLEARANCE_JSON", clearance_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)

    calls = {"worklist": 0, "progress": 0, "clearance": 0}

    def fake_run_worklist(*, output_json=worklist_json, output_md=None, output_csv=None):
        calls["worklist"] += 1
        return {"rows": [{"icao": "RCSS"}]}

    def fake_run_progress(*, output_json=progress_json, output_md=None, output_csv=None):
        calls["progress"] += 1
        payload = {
            "rows": [
                {
                    "icao": "RCSS",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "B",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "sample_counted": True,
                    "duplicate_sample_suppressed": False,
                    "consecutive_pass": 4,
                    "required_clean_samples": 6,
                }
            ]
        }
        write_json(output_json, payload)
        return payload

    def fake_run_clearance(*, output_json=clearance_json, output_md=None, output_csv=None):
        calls["clearance"] += 1
        payload = {"rows": []}
        write_json(output_json, payload)
        return payload

    monkeypatch.setattr(source_board, "run_source_runtime_repair_worklist", fake_run_worklist)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_progress", fake_run_progress)
    monkeypatch.setattr(source_board, "run_source_runtime_repair_clearance_review", fake_run_clearance)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T23:06:09+00:00")

    assert calls == {"worklist": 1, "progress": 1, "clearance": 1}
    assert payload["rows"][0]["icao"] == "RCSS"
    assert payload["rows"][0]["sample_counted"] is True
    assert payload["rows"][0]["consecutive_pass"] == 4


def test_source_quality_execution_board_falls_back_to_source_drilldown_queue(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    source_drilldown_json = tmp_path / "source_drilldown.json"
    write_json(progress_json, {"rows": []})
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        source_drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "RCSS",
                        "priority": "P2",
                        "repair_queue": "observed_source_split_replay",
                        "root_cause": "nowcast_conflict",
                        "current_flow_block_type": "source_context_replay",
                        "data_gap_type": "nowcast_vs_observed_conflict",
                        "next_action": "replay_observed_source_split_against_bucket_truth",
                    },
                    {
                        "icao": "LTFM",
                        "priority": "P2",
                        "repair_queue": "post_peak_closeout_replay",
                        "root_cause": "post_peak_forecast_above_daymax_conflict",
                        "current_flow_block_type": "closeout_replay",
                        "data_gap_type": "post_peak_forecast_vs_observed_daymax_conflict",
                        "next_action": "replay_post_peak_forecast_against_official_observed_bucket",
                    },
                ]
            }
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", source_drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["source_drilldown_fallback_rows"] == 2
    assert payload["summary"]["runtime_repair_execution_rows"] == 0
    assert payload["summary"]["source_drilldown_watch_followup_rows"] == 2
    assert payload["summary"]["by_row_scope"] == {"source_drilldown_watch_followup": 2}
    assert payload["rows"][0]["icao"] == "RCSS"
    assert payload["rows"][0]["action"] == "replay_observed_source_split"
    assert payload["rows"][0]["source_drilldown_fallback"] is True
    assert payload["rows"][0]["row_scope"] == "source_drilldown_watch_followup"
    assert payload["rows"][0]["read_only"] is True
    assert payload["rows"][0]["orders_sent"] == 0
    assert payload["rows"][0]["telegram_sent"] == 0
    assert payload["rows"][0]["risk_limits_changed"] is False
    assert payload["rows"][0]["live_flags_changed"] is False
    assert payload["rows"][1]["icao"] == "LTFM"
    assert payload["rows"][1]["action"] == "replay_post_peak_closeout"


def test_source_quality_execution_board_marks_pending_truth_replay_as_wait_state(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    source_drilldown_json = tmp_path / "source_drilldown.json"
    write_json(progress_json, {"rows": []})
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        source_drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "ZUUU",
                        "priority": "P2",
                        "repair_queue": "nocturnal_daymax_replay",
                        "root_cause": "nocturnal_daymax_taf_nowcast_conflict",
                        "next_action": "replay_daytime_heating_vs_overnight_daymax",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "ZUUU",
                    "city": "Chengdu",
                    "root_cause": "nocturnal_daymax_taf_nowcast_conflict",
                    "current_flow_block_type": "regime_replay_with_timing_context",
                    "repair_queue": "nocturnal_daymax_replay",
                    "data_gap_type": "nocturnal_daymax_vs_daytime_heating_conflict",
                    "replay_evidence_state": "current_truth_pending",
                    "replay_current_status": "pending_truth_replay",
                    "replay_operator_state": "wait_current_truth_and_timing",
                    "replay_operator_action": "wait for current truth and next valid local entry window",
                    "city_timing_status": "preheat_wait",
                }
            ],
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", source_drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["icao"] == "ZUUU"
    assert row["action"] == "replay_nocturnal_daymax_context"
    assert row["immediate_operator_state"] == "wait_current_truth_and_timing"
    assert row["action_detail"] == "wait for current truth and next valid local entry window"
    assert row["replay_current_status"] == "pending_truth_replay"
    assert payload["summary"]["wait_current_truth_and_timing_rows"] == 1
    assert payload["summary"]["repair_review_ready_rows"] == 0
    assert payload["summary"]["top_repairs"][0]["immediate_operator_state"] == "wait_current_truth_and_timing"


def test_source_quality_execution_board_names_taf_context_or_bypass_followup(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    source_drilldown_json = tmp_path / "source_drilldown.json"
    write_json(progress_json, {"rows": []})
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        source_drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "LEMD",
                        "priority": "P2",
                        "repair_queue": "taf_context_or_bypass",
                        "root_cause": "taf_missing",
                        "data_gap_type": "taf_context_missing",
                        "next_action": "restore_taf_or_record_explicit_multisource_bypass",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "root_cause": "taf_missing",
                    "current_flow_block_type": "source_context_replay",
                    "repair_queue": "taf_context_or_bypass",
                    "data_gap_type": "taf_context_missing",
                    "replay_evidence_state": "current_truth_pending",
                    "replay_current_status": "observe_only_replay",
                    "replay_operator_state": "wait_current_truth_and_timing",
                    "replay_operator_action": "wait for current truth and next valid local entry window",
                    "city_timing_status": "preheat_wait",
                }
            ],
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", source_drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["icao"] == "LEMD"
    assert row["action"] == "restore_taf_context_or_bypass"
    assert row["action_detail"] == "wait for current truth and next valid local entry window"
    assert row["immediate_operator_state"] == "wait_current_truth_and_timing"
    assert "taf_context_or_bypass" in row["sample_blockers"]


def test_source_quality_execution_board_orders_review_ready_before_waiting_followups(tmp_path: Path, monkeypatch) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    source_drilldown_json = tmp_path / "source_drilldown.json"
    write_json(progress_json, {"rows": []})
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        source_drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "LEMD",
                        "priority": "P2",
                        "repair_queue": "taf_context_or_bypass",
                        "root_cause": "taf_missing",
                        "data_gap_type": "taf_context_missing",
                    },
                    {
                        "icao": "KBKF",
                        "priority": "P2",
                        "repair_queue": "taf_vs_observed_reconcile",
                        "root_cause": "taf_conflict",
                        "data_gap_type": "taf_vs_observed_conflict",
                    },
                ]
            },
            "rows": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "repair_queue": "taf_context_or_bypass",
                    "root_cause": "taf_missing",
                    "current_flow_block_type": "source_context_replay",
                    "data_gap_type": "taf_context_missing",
                    "replay_evidence_state": "current_truth_pending",
                    "replay_current_status": "observe_only_replay",
                    "replay_operator_state": "wait_current_truth_and_timing",
                    "replay_operator_action": "wait for current truth and next valid local entry window",
                    "city_timing_status": "preheat_wait",
                },
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_queue": "taf_vs_observed_reconcile",
                    "root_cause": "taf_conflict",
                    "current_flow_block_type": "source_context_replay",
                    "data_gap_type": "taf_vs_observed_conflict",
                    "replay_evidence_state": "replay_has_recent_miss",
                    "replay_current_status": "truth_usable_hit",
                    "replay_operator_state": "repair_replay_miss",
                    "next_action": "inspect replay miss before promotion or source trust upgrade",
                },
            ],
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", source_drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    assert [row["icao"] for row in payload["rows"]] == ["KBKF", "LEMD"]
    assert payload["rows"][0]["immediate_operator_state"] == "repair_review_ready"
    assert payload["rows"][1]["immediate_operator_state"] == "wait_current_truth_and_timing"
    assert payload["summary"]["top_repairs"][0]["icao"] == "KBKF"


def test_source_quality_execution_board_source_preference_review_ready_uses_operator_review_action(
    tmp_path: Path, monkeypatch
) -> None:
    progress_json = tmp_path / "progress.json"
    worklist_json = tmp_path / "worklist.json"
    tail_json = tmp_path / "tail.json"
    source_drilldown_json = tmp_path / "source_drilldown.json"
    write_json(progress_json, {"rows": []})
    write_json(worklist_json, {"rows": []})
    write_json(tail_json, {"rows": []})
    write_json(
        source_drilldown_json,
        {
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "FACT",
                        "priority": "P2",
                        "repair_queue": "source_preference_review",
                        "root_cause": "stale_observation",
                        "data_gap_type": "stale_observation",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_queue": "source_preference_review",
                    "root_cause": "stale_observation",
                    "current_flow_block_type": "bootstrap_or_watch",
                    "data_gap_type": "stale_observation",
                    "replay_operator_state": "no_replay_required",
                    "replay_operator_action": "no replay action required for current source row",
                    "city_timing_status": "sniper_window_watch",
                }
            ],
        },
    )
    monkeypatch.setattr(source_board, "PROGRESS_JSON", progress_json)
    monkeypatch.setattr(source_board, "WORKLIST_JSON", worklist_json)
    monkeypatch.setattr(source_board, "TAIL_JSON", tail_json)
    monkeypatch.setattr(source_board, "SOURCE_DRILLDOWN_JSON", source_drilldown_json)

    payload = source_board.build_payload(generated_at_utc="2026-06-16T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["icao"] == "FACT"
    assert row["action"] == "review_source_preference"
    assert row["immediate_operator_state"] == "repair_review_ready"
    assert row["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "keep collecting clean samples" not in row["next_action"]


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
