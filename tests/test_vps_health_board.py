from __future__ import annotations

import subprocess

from scripts import vps_health_board as board
from scripts.vps_process_pressure import process_pressure_summary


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


def test_top_processes_skips_observer_noise_rows(monkeypatch) -> None:
    monkeypatch.setattr(
        board,
        "run_cmd",
        lambda args, timeout=5: (
            0,
            "\n".join(
                [
                    "PID PPID ELAPSED %CPU %MEM COMMAND",
                    "900001 1 00:00 100.0 0.2 ps -eo pid,ppid,etime,pcpu,pmem,args --sort=-pcpu",
                    "900002 1 00:00 32.0 0.7 /opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/scripts/vps_health_board.py",
                    "900003 1 00:01 18.0 0.5 /usr/lib/systemd/systemd --user",
                    "900004 203570 00:01 7.6 0.4 sshd: [accepted]",
                    "437921 1 2-02:46:14 53.1 21.2 /opt/polymeteo_executor/.venv/bin/python polymeteo_unified.py",
                    "695495 456299 00:03 20.1 0.8 /opt/polymeteo_executor/.venv/bin/python scripts/weather_core_pre_signal_evidence_journal.py",
                ]
            ),
            "",
        ),
    )

    rows = board.top_processes(limit=3)

    assert [row["pid"] for row in rows] == [437921, 695495]
    assert all("vps_health_board.py" not in row["command"] for row in rows)
    assert all("ps -eo pid,ppid,etime,pcpu,pmem,args --sort=-pcpu" not in row["command"] for row in rows)
    assert all("systemd --user" not in row["command"] for row in rows)
    assert all("sshd: [accepted]" not in row["command"] for row in rows)


def test_process_pressure_classifies_core_and_lesson_engine() -> None:
    summary = process_pressure_summary(
        [
            {
                "pid": 934148,
                "ppid": 1,
                "etime": "17-02:59:28",
                "pcpu": 77.7,
                "pmem": 33.5,
                "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py",
            },
            {
                "pid": 2074794,
                "ppid": 2074793,
                "etime": "00:52",
                "pcpu": 29.1,
                "pmem": 36.4,
                "command": "/opt/polymeteo_executor/.venv/bin/python scripts/weather_brain_lesson_engine.py",
            },
        ]
    )

    assert summary["dominant_cpu_role"] == "core_runtime"
    assert summary["dominant_memory_role"] == "lesson_engine"
    assert summary["likely_pressure_source"] == "core_runtime_cpu_and_lesson_engine_memory"
    assert summary["by_role"]["core_runtime"]["high_pressure_rows"] == 1
    assert summary["by_role"]["lesson_engine"]["high_pressure_rows"] == 1


def test_next_action_defers_heavy_runs_when_only_load_is_bad() -> None:
    assert board.next_action_for_health(overall="ok", checks={"load": "ok"}) == "no VPS health action needed"
    assert board.next_action_for_health(
        overall="critical",
        checks={"load": "critical", "services": "ok", "journal": "ok", "watched_files": "ok"},
    ) == "defer heavy manual board runs; use narrow read-only checks until VPS load settles"
    assert board.next_action_for_health(
        overall="critical",
        checks={"load": "critical", "services": "critical", "journal": "ok"},
    ) == "investigate critical/warning checks"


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


def test_service_status_marks_missing_systemctl_as_unsupported(monkeypatch) -> None:
    calls = []

    def fake_run_cmd(args, timeout=5):
        calls.append(tuple(args))
        return 127, "", "[Errno 2] No such file or directory: 'systemctl'"

    monkeypatch.setattr(board, "run_cmd", fake_run_cmd)

    result = board.service_status("polymeteo-executor.service")

    assert calls == [("systemctl", "is-active", "polymeteo-executor.service")]
    assert result["status"] == "unsupported"
    assert result["active"] is None


def test_journal_summary_marks_missing_journalctl_as_unsupported(monkeypatch) -> None:
    monkeypatch.setattr(
        board,
        "run_cmd",
        lambda args, timeout=8: (127, "", "[Errno 2] No such file or directory: 'journalctl'"),
    )

    result = board.journal_summary()

    assert result["status"] == "unsupported"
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


def test_journal_actionable_warning_lines_ignores_dns_noise() -> None:
    assert board.journal_actionable_warning_lines(
        {"warning_lines_30m": 5, "by_class": {"dns_noise": 5}}
    ) == 0
    assert board.journal_actionable_warning_lines(
        {"warning_lines_30m": 4, "by_class": {"dns_noise": 2, "timeout": 2}}
    ) == 2


def test_journal_summary_classifies_connection_reset_as_ssh_noise(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 16 06:49:03 host sshd[1]: error: kex_exchange_identification: read: Connection reset by peer\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"ssh_noise": 1}
    assert board.journal_actionable_warning_lines(result) == 0


def test_journal_summary_classifies_degraded_udp_as_dns_noise(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 16 07:31:00 host systemd-resolved[203567]: "
                "Using degraded feature set UDP instead of UDP+EDNS0 for DNS server 67.207.67.3.\n"
                "Jun 17 00:56:56 host systemd-resolved[203567]: "
                "Using degraded feature set TCP instead of UDP for DNS server 67.207.67.2.\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"dns_noise": 2}
    assert board.journal_actionable_warning_lines(result) == 0


def test_journal_summary_classifies_source_fetch_timeout(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 17 00:56:59 host python[1]:   [TAFFetch] fetch failed for "
                "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/CYYZ.TXT: "
                "The read operation timed out\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"source_fetch_timeout": 1}
    assert board.journal_actionable_warning_lines(result) == 1


def test_journal_summary_classifies_station_data_stale_warning(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 17 00:56:24 host python[1]:   [MinuteRuntime] [WARNING] "
                "WATCHDOG WARNING: station data issues active: EGLC:stale(32m)\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"station_data_stale": 1}
    assert board.journal_actionable_warning_lines(result) == 1


def test_journal_summary_classifies_ltac_stale_day_as_non_actionable_noise(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 16 22:00:39 host python[1]:   [LTACProvider] [WARNING] event=ltac_read "
                "station=LTAC status=stale publish_status=published source_kind=canonical_published_surface "
                "legacy_fallback_used=false model_version=x fallback_used=false "
                "error_reason=forecast_date_mismatch:2026-04-22->2026-06-17\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"ltac_stale_day_noise": 1}
    assert board.journal_actionable_warning_lines(result) == 0


def test_journal_summary_classifies_systemd_service_exit_as_service_noise(monkeypatch) -> None:
    monkeypatch.setattr(
        board.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=(
                "Jun 16 22:10:17 host systemd[1]: "
                "polymeteo-executor-autobot.service: Failed with result 'exit-code'.\n"
            ),
            stderr="",
        ),
    )

    result = board.journal_summary()

    assert result["by_class"] == {"service_exit_noise": 1}
    assert board.journal_actionable_warning_lines(result) == 0


def test_tooling_readiness_uses_relaxed_file_age_thresholds(tmp_path) -> None:
    tooling = tmp_path / "polymeteo_2_0_tooling_readiness.json"
    tooling.write_text("{}", encoding="utf-8")
    tooling.touch()
    import os
    os.utime(tooling, (0, 0))

    result = board.file_health(tooling, now_ts=23 * 3600, watch_name="tooling_readiness")

    assert result["status"] == "ok"


def test_tooling_readiness_warns_only_after_daily_cadence_window(tmp_path) -> None:
    tooling = tmp_path / "polymeteo_2_0_tooling_readiness.json"
    tooling.write_text("{}", encoding="utf-8")
    tooling.touch()
    import os
    os.utime(tooling, (0, 0))

    result = board.file_health(tooling, now_ts=25 * 3600, watch_name="tooling_readiness")

    assert result["status"] == "warning"


def test_default_watch_file_age_thresholds_still_apply(tmp_path) -> None:
    paper = tmp_path / "weather_brain_paper_trade_simulator.json"
    paper.write_text("{}", encoding="utf-8")
    paper.touch()
    import os
    os.utime(paper, (0, 0))

    result = board.file_health(paper, now_ts=15 * 3600, watch_name="paper_trade_simulator")

    assert result["status"] == "critical"


def test_long_cycle_boards_use_relaxed_file_age_thresholds(tmp_path) -> None:
    paper = tmp_path / "weather_brain_paper_trade_simulator.json"
    paper.write_text("{}", encoding="utf-8")
    paper.touch()
    import os
    os.utime(paper, (0, 0))

    result = board.file_health(paper, now_ts=55 * 60, watch_name="paper_trade_simulator")

    assert result["status"] == "ok"


def test_evidence_freshness_uses_extra_relaxed_long_cycle_thresholds(tmp_path) -> None:
    evidence = tmp_path / "weather_core_watch_evidence_freshness_board.json"
    evidence.write_text("{}", encoding="utf-8")
    evidence.touch()
    import os
    os.utime(evidence, (0, 0))

    result = board.file_health(evidence, now_ts=55 * 60, watch_name="evidence_freshness")

    assert result["status"] == "ok"


def test_active_cycle_grace_clears_late_cycle_warning(tmp_path) -> None:
    late = tmp_path / "weather_brain_paper_trade_simulator.json"
    late.write_text("{}", encoding="utf-8")
    late.touch()
    import os
    os.utime(late, (0, 0))

    files = {
        "paper_trade_simulator": {
            "path": str(late),
            "exists": True,
            "age_sec": 2000,
            "size_mb": 0.0,
            "status": "warning",
        }
    }
    cycle_state = {
        "in_progress": True,
        "last_start_ts": board.datetime.fromtimestamp(600, tz=board.timezone.utc),
        "last_done_ts": board.datetime.fromtimestamp(300, tz=board.timezone.utc),
    }

    board.apply_active_cycle_artifact_grace(files=files, cycle_state=cycle_state, now_ts=1200.0)

    assert files["paper_trade_simulator"]["status"] == "ok"
    assert files["paper_trade_simulator"]["active_cycle_grace_applied"] is True


def test_active_cycle_grace_clears_evidence_freshness_warning(tmp_path) -> None:
    evidence = tmp_path / "weather_core_watch_evidence_freshness_board.json"
    evidence.write_text("{}", encoding="utf-8")
    evidence.touch()
    import os
    os.utime(evidence, (0, 0))

    files = {
        "evidence_freshness": {
            "path": str(evidence),
            "exists": True,
            "age_sec": 2000,
            "size_mb": 0.0,
            "status": "warning",
        }
    }
    cycle_state = {
        "in_progress": True,
        "last_start_ts": board.datetime.fromtimestamp(600, tz=board.timezone.utc),
        "last_done_ts": board.datetime.fromtimestamp(300, tz=board.timezone.utc),
    }

    board.apply_active_cycle_artifact_grace(files=files, cycle_state=cycle_state, now_ts=1200.0)

    assert files["evidence_freshness"]["status"] == "ok"
    assert files["evidence_freshness"]["active_cycle_grace_applied"] is True


def test_active_cycle_grace_clears_source_reliability_warning(tmp_path) -> None:
    source_reliability = tmp_path / "weather_brain_source_reliability_drilldown_board.json"
    source_reliability.write_text("{}", encoding="utf-8")
    source_reliability.touch()
    import os
    os.utime(source_reliability, (0, 0))

    files = {
        "source_reliability": {
            "path": str(source_reliability),
            "exists": True,
            "age_sec": 3200,
            "size_mb": 0.0,
            "status": "warning",
        }
    }
    cycle_state = {
        "in_progress": True,
        "last_start_ts": board.datetime.fromtimestamp(600, tz=board.timezone.utc),
        "last_done_ts": board.datetime.fromtimestamp(300, tz=board.timezone.utc),
    }

    board.apply_active_cycle_artifact_grace(files=files, cycle_state=cycle_state, now_ts=1200.0)

    assert files["source_reliability"]["status"] == "ok"
    assert files["source_reliability"]["active_cycle_grace_applied"] is True


def test_serialize_cycle_state_converts_datetimes_to_iso_strings() -> None:
    cycle_state = {
        "in_progress": True,
        "last_start_ts": board.datetime(2026, 6, 15, 5, 0, tzinfo=board.timezone.utc),
        "last_done_ts": board.datetime(2026, 6, 15, 4, 30, tzinfo=board.timezone.utc),
    }

    result = board.serialize_cycle_state(cycle_state)

    assert result == {
        "in_progress": True,
        "last_start_ts": "2026-06-15T05:00:00+00:00",
        "last_done_ts": "2026-06-15T04:30:00+00:00",
    }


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
        "active_runner_cycle_state",
        lambda path: {
            "in_progress": True,
            "last_start_ts": board.datetime(2026, 6, 12, 19, 0, tzinfo=board.timezone.utc),
            "last_done_ts": board.datetime(2026, 6, 12, 18, 30, tzinfo=board.timezone.utc),
        },
    )
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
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
    assert payload["warning_count"] == 1
    assert payload["critical_count"] == 1
    assert payload["summary"]["checks"]["load"] == "ok"
    assert payload["summary"]["load_warning_suppressed_by_active_cycle"] is True
    assert payload["summary"]["journal_actionable_warning_lines_30m"] == 1
    assert payload["summary"]["top_cpu_processes"][0]["command"] == "polymeteo_unified.py"
    assert payload["system"]["top_processes"][0]["pcpu"] == 55.5
    assert payload["active_runner_cycle"] == {
        "in_progress": True,
        "last_start_ts": "2026-06-12T19:00:00+00:00",
        "last_done_ts": "2026-06-12T18:30:00+00:00",
    }


def test_build_payload_ignores_unsupported_local_service_and_journal_tools(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-16T20:00:00+00:00")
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
    monkeypatch.setattr(
        board,
        "service_status",
        lambda service: {
            "service": service,
            "active": None,
            "status": "unsupported",
            "error": "[Errno 2] No such file or directory: 'systemctl'",
        },
    )
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(board, "active_runner_cycle_state", lambda path: {"in_progress": False, "last_start_ts": None, "last_done_ts": None})
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
    monkeypatch.setattr(
        board,
        "journal_summary",
        lambda: {
            "warning_lines_30m": 0,
            "status": "unsupported",
            "by_class": {},
            "tail": [],
            "error": "[Errno 2] No such file or directory: 'journalctl'",
        },
    )
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(board, "top_processes", lambda: [])
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}, "tooling_readiness": {}},
    )

    payload = board.build_payload(services=("svc-a", "svc-b"))

    assert payload["overall_status"] == "ok"
    assert payload["summary"]["checks"]["services"] == "unsupported"
    assert payload["summary"]["checks"]["journal"] == "unsupported"
    assert payload["summary"]["services_active"] == []
    assert payload["summary"]["services_down"] == []
    assert payload["summary"]["services_unsupported"] == ["svc-a", "svc-b"]


def test_build_payload_treats_manual_runtime_services_as_non_required(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-07-09T14:30:00+00:00")
    monkeypatch.setattr(board.time, "time", lambda: 0.0)
    monkeypatch.setattr(
        board,
        "system_memory",
        lambda: {
            "mem_total_mib": 4096.0,
            "mem_available_mib": 3000.0,
            "mem_used_mib": 1096.0,
            "swap_total_mib": 2048.0,
            "swap_used_mib": 0.0,
        },
    )
    monkeypatch.setattr(board.os, "getloadavg", lambda: (0.1, 0.1, 0.1))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 2)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(
        board,
        "service_status",
        lambda service: {
            "service": service,
            "active": service != "polymeteo-weather-observer.service",
            "status": "inactive" if service == "polymeteo-weather-observer.service" else "active",
        },
    )
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(board, "active_runner_cycle_state", lambda path: {"in_progress": False, "last_start_ts": None, "last_done_ts": None})
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
    monkeypatch.setattr(board, "journal_summary", lambda: {"warning_lines_30m": 0, "status": "ok", "by_class": {}})
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(board, "top_processes", lambda: [])
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}, "tooling_readiness": {}},
    )

    payload = board.build_payload(
        services=(
            "polymeteo-paper-outcome-observer.service",
            "polymeteo-strict-window-observer.service",
        ),
        manual_services=("polymeteo-weather-observer.service",),
    )

    assert payload["summary"]["checks"]["services"] == "ok"
    assert payload["overall_status"] == "ok"
    assert payload["service_status"] == {
        "polymeteo-paper-outcome-observer.service": "active",
        "polymeteo-strict-window-observer.service": "active",
    }
    assert payload["manual_service_status"] == {"polymeteo-weather-observer.service": "inactive"}
    assert payload["summary"]["manual_services_inactive"] == ["polymeteo-weather-observer.service"]
    assert payload["summary"]["services_down"] == []


def test_build_payload_separates_manual_runtime_stale_files(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-07-09T14:40:00+00:00")
    monkeypatch.setattr(board.time, "time", lambda: 1000.0)
    monkeypatch.setattr(
        board,
        "system_memory",
        lambda: {
            "mem_total_mib": 4096.0,
            "mem_available_mib": 3000.0,
            "mem_used_mib": 1096.0,
            "swap_total_mib": 2048.0,
            "swap_used_mib": 0.0,
        },
    )
    monkeypatch.setattr(board.os, "getloadavg", lambda: (0.1, 0.1, 0.1))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 2)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(board, "service_status", lambda service: {"service": service, "active": True, "status": "active"})

    def fake_file_health(path, now_ts, watch_name=None):
        if watch_name == "live_status":
            return {"status": "critical", "age_sec": 99999}
        return {"status": "ok", "age_sec": 0}

    monkeypatch.setattr(board, "file_health", fake_file_health)
    monkeypatch.setattr(board, "active_runner_cycle_state", lambda path: {"in_progress": False, "last_start_ts": None, "last_done_ts": None})
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
    monkeypatch.setattr(board, "journal_summary", lambda: {"warning_lines_30m": 0, "status": "ok", "by_class": {}})
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(board, "top_processes", lambda: [])
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}, "tooling_readiness": {}},
    )

    payload = board.build_payload(services=("safe-a",), manual_services=())

    assert payload["summary"]["checks"]["watched_files"] == "ok"
    assert payload["overall_status"] == "ok"
    assert payload["summary"]["stale_or_missing_files"] == []
    assert payload["summary"]["manual_runtime_stale_or_missing_files"] == ["live_status"]
    assert payload["summary"]["all_stale_or_missing_files"] == ["live_status"]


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
    assert payload["summary"]["journal_warning_classes_30m"] == {"ssh_noise": 11}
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


def test_default_artifact_dependencies_skip_cyclic_source_reliability_warning() -> None:
    assert "source_reliability" not in board.ARTIFACT_DEPENDENCIES


def test_active_cycle_dependency_grace_suppresses_current_cycle_lag(tmp_path) -> None:
    target = tmp_path / "go.json"
    source = tmp_path / "source.json"
    strict = tmp_path / "strict.json"
    paper = tmp_path / "paper.json"
    for path in (target, source, strict, paper):
        path.write_text("{}", encoding="utf-8")

    import os

    os.utime(target, (500, 500))
    os.utime(source, (900, 900))
    os.utime(strict, (910, 910))
    os.utime(paper, (920, 920))

    old_watch_files = board.WATCH_FILES
    old_dependencies = board.ARTIFACT_DEPENDENCIES
    try:
        board.WATCH_FILES = {
            "go_no_go": target,
            "source_reliability": source,
            "paper_trade_simulator": paper,
            "strict_paper_signal": strict,
        }
        board.ARTIFACT_DEPENDENCIES = {
            "go_no_go": ("source_reliability", "paper_trade_simulator", "strict_paper_signal")
        }
        result = board.artifact_dependency_health(
            files={
                "go_no_go": {"age_sec": 500},
                "source_reliability": {"age_sec": 100},
                "paper_trade_simulator": {"age_sec": 80},
                "strict_paper_signal": {"age_sec": 90},
            },
            now_ts=1000.0,
        )
        board.apply_active_cycle_dependency_grace(
            dependency_health=result,
            files={
                "go_no_go": {"age_sec": 500},
                "source_reliability": {"age_sec": 100},
                "paper_trade_simulator": {"age_sec": 80},
                "strict_paper_signal": {"age_sec": 90},
            },
            cycle_state={
                "in_progress": True,
                "last_start_ts": board.datetime.fromtimestamp(800, tz=board.timezone.utc),
                "last_done_ts": board.datetime.fromtimestamp(700, tz=board.timezone.utc),
            },
            now_ts=1000.0,
        )
    finally:
        board.WATCH_FILES = old_watch_files
        board.ARTIFACT_DEPENDENCIES = old_dependencies

    assert result["status"] == "ok"
    assert result["rows"][0]["status"] == "ok"
    assert result["rows"][0]["active_cycle_grace_applied"] is True
    assert result["rows"][0]["grace_reason"] == "target_not_refreshed_yet_in_current_cycle"


def test_active_cycle_dependency_grace_does_not_hide_real_old_lag(tmp_path) -> None:
    target = tmp_path / "go.json"
    source = tmp_path / "source.json"
    strict = tmp_path / "strict.json"
    paper = tmp_path / "paper.json"
    for path in (target, source, strict, paper):
        path.write_text("{}", encoding="utf-8")

    import os

    os.utime(target, (300, 300))
    os.utime(source, (650, 650))
    os.utime(strict, (660, 660))
    os.utime(paper, (670, 670))

    old_watch_files = board.WATCH_FILES
    old_dependencies = board.ARTIFACT_DEPENDENCIES
    try:
        board.WATCH_FILES = {
            "go_no_go": target,
            "source_reliability": source,
            "paper_trade_simulator": paper,
            "strict_paper_signal": strict,
        }
        board.ARTIFACT_DEPENDENCIES = {
            "go_no_go": ("source_reliability", "paper_trade_simulator", "strict_paper_signal")
        }
        result = board.artifact_dependency_health(
            files={
                "go_no_go": {"age_sec": 700},
                "source_reliability": {"age_sec": 350},
                "paper_trade_simulator": {"age_sec": 330},
                "strict_paper_signal": {"age_sec": 340},
            },
            now_ts=1000.0,
        )
        board.apply_active_cycle_dependency_grace(
            dependency_health=result,
            files={
                "go_no_go": {"age_sec": 700},
                "source_reliability": {"age_sec": 350},
                "paper_trade_simulator": {"age_sec": 330},
                "strict_paper_signal": {"age_sec": 340},
            },
            cycle_state={
                "in_progress": True,
                "last_start_ts": board.datetime.fromtimestamp(800, tz=board.timezone.utc),
                "last_done_ts": board.datetime.fromtimestamp(700, tz=board.timezone.utc),
            },
            now_ts=1000.0,
        )
    finally:
        board.WATCH_FILES = old_watch_files
        board.ARTIFACT_DEPENDENCIES = old_dependencies

    assert result["status"] == "warning"
    assert result["rows"][0]["status"] == "warning"
    assert not result["rows"][0].get("active_cycle_grace_applied")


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


def test_active_cycle_load_is_expected_for_known_runner_processes() -> None:
    assert board.active_cycle_load_is_expected(
        load_per_cpu=2.14,
        cycle_state={"in_progress": True},
        top_process_rows=[
            {"pcpu": 58.1, "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pcpu": 29.0, "command": "/opt/polymeteo_executor/.venv/bin/python scripts/thermal_core_quote_enricher.py"},
        ],
    )


def test_active_cycle_load_suppresses_exact_warning_threshold_for_known_processes() -> None:
    assert board.active_cycle_load_is_expected(
        load_per_cpu=2.0,
        cycle_state={"in_progress": True},
        top_process_rows=[
            {"pcpu": 61.5, "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pcpu": 40.5, "command": "/opt/polymeteo_executor/.venv/bin/python scripts/forward_core_evidence_board.py"},
        ],
    )


def test_active_cycle_load_is_not_suppressed_for_unexpected_process_mix() -> None:
    assert not board.active_cycle_load_is_expected(
        load_per_cpu=2.14,
        cycle_state={"in_progress": True},
        top_process_rows=[
            {"pcpu": 58.1, "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pcpu": 29.0, "command": "/usr/bin/ffmpeg unexpected-heavy-job"},
        ],
    )


def test_active_cycle_load_ignores_operator_session_noise() -> None:
    assert board.active_cycle_load_is_expected(
        load_per_cpu=2.14,
        cycle_state={"in_progress": True},
        top_process_rows=[
            {"pcpu": 58.1, "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pcpu": 29.0, "command": "/opt/polymeteo_executor/.venv/bin/python scripts/thermal_core_quote_enricher.py"},
            {"pcpu": 17.1, "command": "/usr/lib/systemd/systemd --user"},
            {"pcpu": 7.6, "command": "sshd: [accepted]"},
        ],
    )


def test_build_payload_suppresses_expected_active_cycle_load_warning(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-16T09:00:00+00:00")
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
    monkeypatch.setattr(board.os, "getloadavg", lambda: (2.14, 1.8, 1.6))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(board, "service_status", lambda service: {"service": service, "active": True, "status": "active"})
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(
        board,
        "active_runner_cycle_state",
        lambda path: {
            "in_progress": True,
            "last_start_ts": board.datetime(2026, 6, 16, 8, 35, tzinfo=board.timezone.utc),
            "last_done_ts": board.datetime(2026, 6, 16, 8, 30, tzinfo=board.timezone.utc),
        },
    )
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
    monkeypatch.setattr(board, "journal_summary", lambda: {"warning_lines_30m": 0, "status": "ok", "by_class": {}})
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(
        board,
        "top_processes",
        lambda: [
            {"pid": 1, "pcpu": 58.1, "pmem": 20.0, "etime": "02:38", "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pid": 2, "pcpu": 29.0, "pmem": 7.9, "etime": "01:45", "command": "/opt/polymeteo_executor/.venv/bin/python scripts/thermal_core_quote_enricher.py"},
        ],
    )
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {"live_status": {}, "evidence_freshness": {}, "go_no_go": {}, "strict_paper_signal": {}, "tooling_readiness": {}},
    )

    payload = board.build_payload(services=("svc-ok",))

    assert payload["summary"]["checks"]["load"] == "ok"
    assert payload["summary"]["load_warning_suppressed_by_active_cycle"] is True
    assert payload["overall_status"] == "ok"


def test_build_payload_uses_live_status_running_as_active_cycle_load_fallback(monkeypatch) -> None:
    monkeypatch.setattr(board, "now_utc", lambda: "2026-06-17T01:30:00+00:00")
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
    monkeypatch.setattr(board.os, "getloadavg", lambda: (2.26, 1.8, 1.6))
    monkeypatch.setattr(board.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(board, "disk_usage", lambda path: {"used_pct": 45.0, "free_gib": 25.0})
    monkeypatch.setattr(board, "service_status", lambda service: {"service": service, "active": True, "status": "active"})
    monkeypatch.setattr(board, "file_health", lambda path, now_ts, watch_name=None: {"status": "ok"})
    monkeypatch.setattr(
        board,
        "active_runner_cycle_state",
        lambda path: {"in_progress": False, "last_start_ts": None, "last_done_ts": None},
    )
    monkeypatch.setattr(board, "apply_active_cycle_artifact_grace", lambda files, cycle_state, now_ts: None)
    monkeypatch.setattr(board, "journal_summary", lambda: {"warning_lines_30m": 0, "status": "ok", "by_class": {}})
    monkeypatch.setattr(board, "artifact_dependency_health", lambda files, now_ts: {"status": "ok", "rows": []})
    monkeypatch.setattr(
        board,
        "top_processes",
        lambda: [
            {"pid": 1, "pcpu": 61.1, "pmem": 20.0, "etime": "05:02:53", "command": "/opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_executor/polymeteo_unified.py"},
            {"pid": 2, "pcpu": 25.0, "pmem": 1.3, "etime": "00:08", "command": "/opt/polymeteo_executor/.venv/bin/python scripts/weather_brain_source_reliability_drilldown_board.py"},
        ],
    )

    def fake_read_json(path):
        if path == board.WATCH_FILES["live_status"]:
            return {
                "overall_status": "ok",
                "cycle_status": "running",
                "cycle_last_success_at": "2026-06-17T00:56:53+00:00",
            }
        return {}

    monkeypatch.setattr(board, "read_json", fake_read_json)
    monkeypatch.setattr(
        board,
        "board_statuses",
        lambda: {
            "live_status": {"overall_status": "ok", "cycle_status": "running"},
            "evidence_freshness": {},
            "go_no_go": {},
            "strict_paper_signal": {},
            "tooling_readiness": {},
        },
    )

    payload = board.build_payload(services=("svc-ok",))

    assert payload["active_runner_cycle"]["in_progress"] is True
    assert payload["active_runner_cycle"]["in_progress_source"] == "live_status"
    assert payload["active_runner_cycle"]["last_start_ts"] == "2026-06-17T00:56:53+00:00"
    assert payload["summary"]["checks"]["load"] == "ok"
    assert payload["summary"]["checks"]["artifact_dependencies"] == "ok"
    assert payload["summary"]["artifact_dependency_warnings"] == []
    assert payload["summary"]["load_warning_suppressed_by_active_cycle"] is True
    assert payload["overall_status"] == "ok"
