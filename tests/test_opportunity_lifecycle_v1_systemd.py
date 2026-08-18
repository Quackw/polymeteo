from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def text(name):
    return (ROOT / "deploy/systemd" / name).read_text(encoding="utf-8")


def test_service_is_read_only_paper_observer():
    unit = text("weather-opportunity-lifecycle-v1.service")
    assert "PrivateNetwork=true" in unit
    assert "NoNewPrivileges=true" in unit
    assert "MemoryMax=96M" in unit
    assert "CPUQuota=3%" in unit
    assert "ReadOnlyPaths=" in unit
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/opportunity_lifecycle_v1" in unit
    assert "/opt/polymeteo_executor/.env" in unit
    assert "--output /opt/weather-hunt/new-chat/outputs/opportunity_lifecycle_v1/latest.json" in unit


def test_path_watches_only_frozen_strategy_states():
    unit = text("weather-opportunity-lifecycle-v1.path")
    assert unit.count("PathChanged=") == 5
    assert "weather_confirmed_transition_cycle6_v1/state.json" in unit
    assert "weather_confirmed_rotation_cycle6_v1/state.json" in unit
    assert "pre_rotation_market_lag_receiver_v1/state.json" in unit
    assert "pre_rotation_market_lag_receiver_v2/state.json" in unit
    assert "station_jump_transition_lifecycle_v1/latest.json" in unit


def test_tmpfiles_precreates_namespace_write_target():
    value = (ROOT / "deploy/tmpfiles/weather-opportunity-lifecycle-v1.conf").read_text(encoding="utf-8")
    assert "/run/weather-opportunity-lifecycle-v1" in value
    assert "/opt/weather-hunt/new-chat/outputs/opportunity_lifecycle_v1" in value
