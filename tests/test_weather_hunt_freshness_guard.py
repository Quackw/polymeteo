import importlib.util
import json
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "deploy" / "bin" / "weather_hunt_freshness_guard.py"
SPEC = importlib.util.spec_from_file_location("weather_hunt_freshness_guard", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def write_board(root: Path, prefix: str, status: str) -> None:
    (root / f"{prefix}2026-08-03.json").write_text(json.dumps({"status": status}), encoding="utf-8")


def write_paper_health(root: Path, status: str = "NEEDS_EVIDENCE") -> None:
    (root / "PAPER_EVIDENCE_HEALTH.json").write_text(
        json.dumps({"overall_status": status}), encoding="utf-8"
    )


def test_noncritical_gap_is_warning_not_failure(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "warning_observation_incomplete")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:warning_observation_incomplete"
    ]


def test_integrity_gap_is_warning_not_observation_failure(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "warning_integrity_incomplete")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:warning_integrity_incomplete"
    ]


def test_running_cycle_is_warming_warning_not_false_green(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "running")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:running"
    ]


def test_integrity_block_is_visible_but_does_not_restart_live_process(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "blocked_integrity")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:blocked_integrity"
    ]


def test_transient_error_from_intentional_live_hardening_block_is_warning(tmp_path):
    (tmp_path / "weather_live_preprint_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "failed_steps": ["build_project_integrity_audit"],
                "last_steps": [
                    {
                        "name": "build_project_integrity_audit",
                        "status": "error",
                        "returncode": 2,
                        "stdout_tail": json.dumps(
                            {
                                "status": "block",
                                "blockers": ["hardening guard is block"],
                            }
                        ),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:"
        "intentional_live_hardening_block"
    ]


def test_hardening_signature_does_not_hide_an_additional_failed_step(tmp_path):
    (tmp_path / "weather_live_preprint_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "failed_steps": [
                    "build_project_integrity_audit",
                    "refresh_market_quotes",
                ],
                "last_steps": [
                    {
                        "name": "build_project_integrity_audit",
                        "returncode": 2,
                        "stdout_tail": "hardening guard is block",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:error"]
    assert warnings == []


def test_hardening_signature_does_not_hide_an_additional_integrity_blocker(tmp_path):
    (tmp_path / "weather_live_preprint_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "failed_steps": ["build_project_integrity_audit"],
                "last_steps": [
                    {
                        "name": "build_project_integrity_audit",
                        "returncode": 2,
                        "stdout_tail": json.dumps(
                            {
                                "status": "block",
                                "blockers": [
                                    "python syntax errors: 4",
                                    "hardening guard is block",
                                ],
                            }
                        ),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:error"]
    assert warnings == []


def test_critical_degradation_still_fails(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "degraded_weather_refresh")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:degraded_weather_refresh"]
    assert warnings == []


def test_missing_owned_paper_health_fails(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == ["PAPER_EVIDENCE_HEALTH.json:missing"]
    assert warnings == []


def test_broken_paper_health_fails_instead_of_false_green(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path, "BROKEN")

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == ["PAPER_EVIDENCE_HEALTH.json:overall_status:broken"]
    assert warnings == []


def test_broken_paper_health_can_be_visible_without_failing_loop_liveness(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path, "BROKEN")

    problems, warnings = MODULE.check(
        300, tmp_path, paper_evidence_warning_only=True
    )

    assert problems == []
    assert warnings == ["PAPER_EVIDENCE_HEALTH.json:overall_status:broken"]


def test_loop_failure_still_fails_when_paper_evidence_is_warning_only(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "error")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path, "BROKEN")

    problems, warnings = MODULE.check(
        300, tmp_path, paper_evidence_warning_only=True
    )

    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:error"]
    assert warnings == ["PAPER_EVIDENCE_HEALTH.json:overall_status:broken"]


def test_broken_paper_health_does_not_request_collector_recovery(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path, "BROKEN")

    problems, warnings = MODULE.check(
        300, tmp_path, include_paper_evidence=False
    )

    assert problems == []
    assert warnings == []


def test_stale_collector_still_requests_recovery_without_paper_health(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    old = (tmp_path / "weather_live_preprint_loop_2026-08-03.json").stat().st_mtime
    import os
    os.utime(
        tmp_path / "weather_live_preprint_loop_2026-08-03.json",
        (old - 1000, old - 1000),
    )

    problems, warnings = MODULE.check(
        300, tmp_path, include_paper_evidence=False
    )

    assert len(problems) == 1
    assert ":stale:" in problems[0]
    assert warnings == []


def test_recovery_unit_conditions_restart_on_runtime_health_only():
    unit = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-hunt-recover.service"
    ).read_text(encoding="utf-8")
    assert "ExecCondition=" in unit
    assert "--recovery-if-runtime-broken" in unit
    assert "ExecStart=/bin/systemctl restart weather-hunt.service" in unit


def test_healthcheck_dropin_separates_loop_liveness_from_paper_verdict():
    dropin = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-hunt-healthcheck.service.d"
        / "70-paper-evidence-warning-only.conf"
    ).read_text(encoding="utf-8")
    assert "ExecStart=" in dropin
    assert "--max-age-sec 900" in dropin
    assert "--paper-evidence-warning-only" in dropin


def test_needs_evidence_is_truthful_healthy_runtime_state(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path, "NEEDS_EVIDENCE")

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == []


def test_fresh_retained_upstream_degradation_does_not_restart_local_loop(tmp_path):
    (tmp_path / "weather_live_preprint_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "failed_steps": [
                    "refresh_weather_cycle",
                    "guard_day_state_full_snapshot",
                ],
            }
        ),
        encoding="utf-8",
    )
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)
    (tmp_path / "weather_day_state_guard.json").write_text(
        json.dumps(
            {
                "status": "degraded",
                "stale_snapshot_promoted_as_healthy": False,
                "merged_health": {
                    "all_observations_retained": True,
                    "blocking_signal_filter_added": False,
                },
            }
        ),
        encoding="utf-8",
    )

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:upstream_day_state_degraded"
    ]


def test_upstream_degradation_without_truth_contract_still_fails(tmp_path):
    (tmp_path / "weather_live_preprint_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "failed_steps": ["guard_day_state_full_snapshot"],
            }
        ),
        encoding="utf-8",
    )
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_paper_health(tmp_path)
    (tmp_path / "weather_day_state_guard.json").write_text(
        json.dumps({"status": "degraded"}), encoding="utf-8"
    )

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:error"]
    assert warnings == []


def test_fresh_cycle_started_evidence_does_not_restart_active_loop(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "ok")
    (tmp_path / "weather_hot_city_watch_loop_2026-08-03.json").write_text(
        json.dumps(
            {
                "status": "error",
                "last_steps": [{"name": "cycle_started", "status": "running"}],
            }
        ),
        encoding="utf-8",
    )
    write_paper_health(tmp_path)

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_hot_city_watch_loop_2026-08-03.json:status:running"
    ]
