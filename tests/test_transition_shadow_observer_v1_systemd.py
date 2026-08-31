from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_service_is_resource_bounded_and_shadow_only() -> None:
    text = (ROOT / "deploy/systemd/weather-transition-v2-shadow-observer-v1.service").read_text()
    assert "run_transition_shadow_observer_v1.py" in text
    assert "transition_v2_shadow_observer_v1/journal.jsonl" in text
    assert "CPUQuota=40%" in text
    assert "CPUWeight=800" in text
    assert "IOSchedulingClass=best-effort" in text
    assert "MemoryMax=256M" in text
    assert "NoNewPrivileges=true" in text
    for forbidden in (
        "operator_paper_portfolio", "owner_replacement", "--live",
        "telegram", "place-order", "risk",
    ):
        assert forbidden not in text.lower()


def test_timer_is_slow_bounded_observation_not_hot_loop() -> None:
    text = (ROOT / "deploy/systemd/weather-transition-v2-shadow-observer-v1.timer").read_text()
    assert "OnUnitInactiveSec=5min" in text
    assert "RandomizedDelaySec=20s" in text
    assert "Persistent=true" in text


def test_path_runs_only_after_completed_atomic_cycle() -> None:
    text = (
        ROOT / "deploy/systemd/weather-transition-v2-shadow-observer-v1.path"
    ).read_text()
    assert "PathChanged=/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/observer_trigger.json" in text
    assert "Unit=weather-transition-v2-shadow-observer-v1.service" in text
    assert "requests.jsonl" not in text
    assert "latest.json" not in text
