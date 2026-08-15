from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-early-inertia-causal-shadow-v1.service"
PATH_UNIT = ROOT / "deploy/systemd/weather-early-inertia-causal-shadow-v1.path"
TIMER = ROOT / "deploy/systemd/weather-early-inertia-causal-shadow-v1.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-early-inertia-causal-shadow-v1.conf"


def test_service_is_offline_bounded_and_has_no_money_permissions() -> None:
    text = SERVICE.read_text()
    assert "PrivateNetwork=true" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectSystem=strict" in text
    assert "CPUQuota=3%" in text
    assert "MemoryMax=96M" in text
    assert "--contract /opt/weather-hunt/new-chat/config/early_inertia_causal_shadow_v1.json" in text
    assert "--atomic-archive-dir /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/archive" in text
    assert "--source-authority /opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/early_inertia_causal_shadow_v1" in text
    assert "/root/.ssh" in text and "/opt/polymeteo_executor/.env" in text


def test_path_timer_and_tmpfiles_target_only_the_research_observer() -> None:
    path_text = PATH_UNIT.read_text()
    timer_text = TIMER.read_text()
    tmpfiles_text = TMPFILES.read_text()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in path_text
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/official_weather_closeouts/latest.json" in path_text
    assert "Unit=weather-early-inertia-causal-shadow-v1.service" in path_text
    assert "OnCalendar=*:0/15" in timer_text
    assert "early_inertia_causal_shadow_v1" in tmpfiles_text
