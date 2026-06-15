from __future__ import annotations

import subprocess

from scripts import vps_health_board as board


def test_parse_meminfo_computes_memory_and_swap_usage() -> None:
    mem = board.parse_meminfo(
        "\n".join(
            [
                "MemTotal:        2048000 kB",
                "MemAvailable:   1024000 kB",
                "SwapTotal:       512000 kB",
                "SwapFree:        256000 kB",
            ]
        )
    )

    assert mem["mem_total_mib"] == 2000.0
    assert mem["mem_available_mib"] == 1000.0
    assert mem["mem_used_mib"] == 1000.0
    assert mem["swap_used_mib"] == 250.0


def test_threshold_classification_for_low_memory() -> None:
    assert board.classify_threshold(100, warn=350, critical=150, higher_bad=False) == "critical"
    assert board.classify_threshold(250, warn=350, critical=150, higher_bad=False) == "warning"
    assert board.classify_threshold(900, warn=350, critical=150, higher_bad=False) == "ok"


def test_threshold_classification_for_disk() -> None:
    assert board.classify_threshold(95, warn=80, critical=90) == "critical"
    assert board.classify_threshold(85, warn=80, critical=90) == "warning"
    assert board.classify_threshold(44, warn=80, critical=90) == "ok"


def test_top_processes_parses_ps_snapshot(monkeypatch) -> None:
    monkeypatch.setattr(
        board,
        "run_cmd",
        lambda args, timeout=5: (
            0,
            "\n".join(
                [
                    "PID PPID ELAPSED %CPU %MEM COMMAND",
                    "437921 1 2-02:46:14 53.1 21.2 /opt/polymeteo_executor/.venv/bin/python polymeteo_unified.py",
                    "695495 456299 00:03 20.1 0.8 /opt/polymeteo_executor/.venv/bin/python scripts/weather_core_pre_signal_evidence_journal.py",
                ]
            ),
            "",
        ),
    )

    rows = board.top_processes(limit=2)

    assert rows[0]["pid"] == 437921
    assert rows[0]["pcpu"] == 53.1
    assert "polymeteo_unified.py" in rows[0]["command"]
    assert rows[1]["ppid"] == 456299


def test_journal_summary_ignores_no_entries_placeholder(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout="-- No entries --\n",
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["status"] == "ok"
    assert result["warning_lines_30m"] == 0
    assert result["by_class"] == {}
    assert result["tail"] == []


def test_journal_actionable_warning_lines_ignores_ssh_noise() -> None:
    assert board.journal_actionable_warning_lines(
        {"warning_lines_30m": 11, "by_class": {"ssh_noise": 11}}
    ) == 0
    assert board.journal_actionable_warning_lines(
        {"warning_lines_30m": 4, "by_class": {"ssh_noise": 3, "timeout": 1}}
    ) == 1


def test_tooling_readiness_uses_relaxed_file_age_thresholds(tmp_path) -> None:
    tooling = tmp_path / "polymeteo_2_0_tooling_readiness.json"
    tooling.write_text("{}", encoding="utf-8")
    tooling.touch()
    import os
    os.utime(tooling, (0, 0))

    result = board.file_health(tooling, now_ts=15 * 3600, watch_name="tooling_readiness")

    assert result["status"] == "warning"


def test_default_watch_file_age_thresholds_still_apply(tmp_path) -> None:
    paper = tmp_path / "weather_brain_paper_trade_simulator.json"
    paper.write_text("{}", encoding="utf-8")
    paper.touch()
    import os
    os.utime(paper, (0, 0))

    result = board.file_health(paper, now_ts=15 * 3600, watch_name="paper_trade_simulator")

    assert result["status"] == "critical"


def test_build_payload_promotes_summary_aliases(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-12T20:00:00+00:00")
    monkeypatch.setattr(board.time, "time", lambda: 0.0)
    monkeypatch.setattr(
        board,
        "system_memory",
        lambda: {
            "mem_total_mib": 2000.0,
            "mem_available_mib": 1000.0,
            "mem_used_mib": 1000.0,
            "swap_total_mib": 500.0,
            "swap_used_mib": 250.0,
        },
    )
    monkeypatch.setattr(board.os, "getloadavg", lambda: (2.0, 1.5, 1.0))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(
        board,
        "service_status",
        lambda service: {"service": service, "active": service != "svc-down", "status": "active" if service != "svc-down" else "failed"},
    )
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(
        board,
        "journal_summary",
        lambda: {"warning_lines_30m": 1, "status": "ok", "by_class": {"other_warning": 1}},
    )
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(
        board,
        "top_processes",
        lambda: [{"pid": 123, "pcpu": 55.5, "pmem": 10.0, "etime": "01:00", "command": "polymeteo_unified.py"}],
    )
    monkeypatch.setattr(board, "board_statuses", lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}})

    payload = board.build_payload(services=("svc-ok", "svc-down"))

    assert payload["generated_at"] == payload["generated_at_utc"] == "2026-06-12T20:00:00+00:00"
    assert payload["overall_status"] == "critical"
    assert payload["service_status"] == {"svc-ok": "active", "svc-down": "failed"}
    assert payload["warning_count"] == 2
    assert payload["critical_count"] == 1
    assert payload["summary"]["journal_actionable_warning_lines_30m"] == 1
    assert payload["summary"]["top_cpu_processes"][0]["command"] == "polymeteo_unified.py"
    assert payload["system"]["top_processes"][0]["pcpu"] == 55.5


def test_build_payload_keeps_pure_ssh_journal_noise_non_actionable(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-15T09:40:00+00:00")
    monkeypatch.setattr(board.time, "time", lambda: 0.0)
    monkeypatch.setattr(
        board,
        "system_memory",
        lambda: {
            "mem_total_mib": 2000.0,
            "mem_available_mib": 1000.0,
            "mem_used_mib": 1000.0,
            "swap_total_mib": 500.0,
            "swap_used_mib": 250.0,
        },
    )
    monkeypatch.setattr(board.os, "getloadavg", lambda: (1.0, 1.0, 1.0))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 2)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(board, "service_status", lambda service: {"service": service, "active": True, "status": "active"})
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(
        board,
        "journal_summary",
        lambda: {"warning_lines_30m": 11, "status": "ok", "by_class": {"ssh_noise": 11}},
    )
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(board, "top_processes", lambda: [])
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}, "tooling_readiness": {}},
    )

    payload = board.build_payload(services=("svc-ok",))

    assert payload["summary"]["checks"]["journal"] == "ok"
    assert payload["summary"]["journal_warning_lines_30m"] == 11
    assert payload["summary"]["journal_actionable_warning_lines_30m"] == 0
    assert payload["overall_status"] == "ok"


def test_main_returns_zero_by_default_even_when_status_is_critical(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        board,
        "build_payload",
        lambda: {"overall_status": "critical", "summary": {"checks": {"services": "critical"}}},
    )
    monkeypatch.setattr(board, "write_outputs", lambda payload, output_json, output_md: None)

    rc = board.main(["--output-json", str(tmp_path / "out.json"), "--output-md", str(tmp_path / "out.md")])

    assert rc == 0


def test_main_can_fail_on_critical_when_requested(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        board,
        "build_payload",
        lambda: {"overall_status": "critical", "summary": {"checks": {"services": "critical"}}},
    )
    monkeypatch.setattr(board, "write_outputs", lambda payload, output_json, output_md: None)

    rc = board.main(
        [
            "--output-json",
            str(tmp_path / "out.json"),
            "--output-md",
            str(tmp_path / "out.md"),
            "--fail-on-critical",
        ]
    )

    assert rc == 2


def test_artifact_dependency_health_warns_when_target_is_older_than_upstream(tmp_path) -> None:
    target = tmp_path / "go.json"
    upstream = tmp_path / "source.json"
    target.write_text("{}", encoding="utf-8")
    upstream.write_text("{}", encoding="utf-8")

    old_watch_files = board.WATCH_FILES
    old_dependencies = board.ARTIFACT_DEPENDENCIES
    try:
        board.WATCH_FILES = {
            "go_no_go": target,
            "source_reliability": upstream,
            "paper_trade_simulator": upstream,
            "strict_paper_signal": upstream,
        }
        board.ARTIFACT_DEPENDENCIES = {
            "go_no_go": ("source_reliability", "paper_trade_simulator", "strict_paper_signal")
        }
        result = board.artifact_dependency_health(
            files={
                "go_no_go": {"age_sec": 600},
                "source_reliability": {"age_sec": 100},
                "paper_trade_simulator": {"age_sec": 100},
                "strict_paper_signal": {"age_sec": 100},
            },
            now_ts=1000.0,
        )
    finally:
        board.WATCH_FILES = old_watch_files
        board.ARTIFACT_DEPENDENCIES = old_dependencies

    assert result["status"] == "warning"
    assert result["rows"][0]["target"] == "go_no_go"
    assert result["rows"][0]["newer_upstreams"] == [
        "source_reliability",
        "paper_trade_simulator",
        "strict_paper_signal",
    ]


def test_artifact_dependency_health_warns_when_source_reliability_is_older_than_runtime_repair_inputs(tmp_path) -> None:
    target = tmp_path / "source_reliability.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    clearance = tmp_path / "clearance.json"
    for path in (target, worklist, progress, clearance):
        path.write_text("{}", encoding="utf-8")

    old_watch_files = board.WATCH_FILES
    old_dependencies = board.ARTIFACT_DEPENDENCIES
    try:
        board.WATCH_FILES = {
            "source_reliability": target,
            "source_runtime_repair_worklist": worklist,
            "source_runtime_repair_progress": progress,
            "source_runtime_repair_clearance": clearance,
        }
        board.ARTIFACT_DEPENDENCIES = {
            "source_reliability": (
                "source_runtime_repair_worklist",
                "source_runtime_repair_progress",
                "source_runtime_repair_clearance",
            )
        }
        result = board.artifact_dependency_health(
            files={
                "source_reliability": {"age_sec": 600},
                "source_runtime_repair_worklist": {"age_sec": 100},
                "source_runtime_repair_progress": {"age_sec": 100},
                "source_runtime_repair_clearance": {"age_sec": 100},
            },
            now_ts=1000.0,
        )
    finally:
        board.WATCH_FILES = old_watch_files
        board.ARTIFACT_DEPENDENCIES = old_dependencies

    assert result["status"] == "warning"
    assert result["rows"][0]["target"] == "source_reliability"
    assert result["rows"][0]["newer_upstreams"] == [
        "source_runtime_repair_worklist",
        "source_runtime_repair_progress",
        "source_runtime_repair_clearance",
    ]


def test_build_payload_marks_herbie_runtime_warning_from_tooling_block(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-13T10:20:00+00:00")
    monkeypatch.setattr(board.time, "time", lambda: 0.0)
    monkeypatch.setattr(
        board,
        "system_memory",
        lambda: {
            "mem_total_mib": 2000.0,
            "mem_available_mib": 1000.0,
            "mem_used_mib": 1000.0,
            "swap_total_mib": 500.0,
            "swap_used_mib": 250.0,
        },
    )
    monkeypatch.setattr(board.os, "getloadavg", lambda: (1.0, 1.0, 1.0))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 2)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(board, "service_status", lambda service: {"service": service, "active": True, "status": "active"})
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(board, "journal_summary", lambda: {"warning_lines_30m": 0, "status": "ok", "by_class": {}})
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(board, "top_processes", lambda: [])
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {
            "live_status": {},
            "evidence_freshness": {},
            "go_no_go": {},
            "strict_paper_signal": {},
            "tooling_readiness": {"verdict": "blocked", "critical_missing": ["conda Herbie runner", "herbie runtime imports"]},
        },
    )

    payload = board.build_payload(services=("svc-ok",))

    assert payload["summary"]["checks"]["herbie_shadow_runtime"] == "warning"
    assert payload["summary"]["herbie_shadow_runtime_status"] == "warning"
    assert payload["overall_status"] == "warning"
