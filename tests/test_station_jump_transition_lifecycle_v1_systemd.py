from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_transition_lifecycle_service_is_isolated_paper_only() -> None:
    service = (
        ROOT / "deploy/systemd/weather-station-jump-transition-lifecycle-v1.service"
    ).read_text()
    assert "build_station_jump_transition_lifecycle_v1.py" in service
    assert "station_jump_transition_lifecycle_v1.json" in service
    assert "station_max_jump_forward_cohort_v1/state.json" in service
    assert "atomic_probability_passport/latest.json" in service
    assert "PrivateNetwork=true" in service
    assert "NoNewPrivileges=true" in service
    assert "ProtectSystem=strict" in service
    assert "InaccessiblePaths=" in service
    assert "polymeteo_executor/.env" in service
    assert "--send" not in service
    assert "telegram" not in next(
        line for line in service.splitlines() if line.startswith("ExecStart=")
    ).lower()


def test_transition_lifecycle_cpu_budget_cannot_collide_with_timeout() -> None:
    service = (
        ROOT / "deploy/systemd/weather-station-jump-transition-lifecycle-v1.service"
    ).read_text()
    timeout = int(next(
        line.split("=", 1)[1] for line in service.splitlines()
        if line.startswith("TimeoutStartSec=")
    ))
    quota = float(next(
        line.split("=", 1)[1].rstrip("%") for line in service.splitlines()
        if line.startswith("CPUQuota=")
    )) / 100.0
    assert timeout == 240
    assert quota == 0.15
    # The source receipt index keeps receipt verification linear.  Retain the
    # original wall/CPU envelope rather than masking regressions with capacity.
    assert timeout * quota >= 36.0


def test_transition_lifecycle_schedule_follows_each_five_minute_generation() -> None:
    timer = (
        ROOT / "deploy/systemd/weather-station-jump-transition-lifecycle-v1.timer"
    ).read_text()
    assert "OnCalendar=*-*-* *:04,09,14,19,24,29,34,39,44,49,54,59:30" in timer
    assert "Persistent=true" in timer
    assert "RandomizedDelaySec=5s" in timer


def test_transition_path_observes_only_forward_state_changes() -> None:
    path = (
        ROOT / "deploy/systemd/weather-station-jump-transition-lifecycle-v1.path"
    ).read_text()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/station_max_jump_forward_cohort_v1/state.json" in path
    assert "weather-station-jump-transition-lifecycle-v1.service" in path


def test_transition_tmpfiles_owns_only_dedicated_output() -> None:
    conf = (
        ROOT / "deploy/tmpfiles/weather-station-jump-transition-lifecycle-v1.conf"
    ).read_text()
    assert conf.strip() == (
        "d /opt/weather-hunt/new-chat/outputs/"
        "station_jump_transition_lifecycle_v1 0755 root root -"
    )
