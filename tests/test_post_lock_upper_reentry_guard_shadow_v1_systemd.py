from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-post-lock-upper-reentry-guard-shadow-v1.service"
PATH_UNIT = ROOT / "deploy/systemd/weather-post-lock-upper-reentry-guard-shadow-v1.path"
TIMER = ROOT / "deploy/systemd/weather-post-lock-upper-reentry-guard-shadow-v1.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-post-lock-upper-reentry-guard-shadow-v1.conf"


def test_service_is_offline_bounded_and_reads_only_causal_sources() -> None:
    text = SERVICE.read_text()
    assert "PrivateNetwork=true" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectSystem=strict" in text
    assert "CPUQuota=4%" in text
    assert "MemoryMax=128M" in text
    assert "--contract /opt/weather-hunt/new-chat/config/post_lock_upper_reentry_guard_shadow_v1.json" in text
    assert "--lab-state /opt/weather-hunt/new-chat/outputs/weather_reprice_strategy_lab_v1/state.json" in text
    assert "--atomic /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in text
    assert "--atomic-archive-dir /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/archive" in text
    assert "--official-closeouts /opt/weather-hunt/new-chat/outputs/official_weather_closeouts/latest.json" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/post_lock_upper_reentry_guard_shadow_v1" in text
    assert "/root/.ssh" in text and "/opt/polymeteo_executor/.env" in text


def test_path_timer_and_tmpfiles_target_only_guard_observer() -> None:
    path_text, timer_text, tmpfiles_text = PATH_UNIT.read_text(), TIMER.read_text(), TMPFILES.read_text()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/weather_reprice_strategy_lab_v1/state.json" in path_text
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in path_text
    assert "Unit=weather-post-lock-upper-reentry-guard-shadow-v1.service" in path_text
    assert "OnCalendar=*:0/15" in timer_text
    assert "post_lock_upper_reentry_guard_shadow_v1" in tmpfiles_text
