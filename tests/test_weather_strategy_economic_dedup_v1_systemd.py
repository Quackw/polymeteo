from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dedup_service_is_offline_read_only_and_bounded():
    service = (ROOT / "deploy/systemd/weather-strategy-economic-dedup-v1.service").read_text()
    assert "build_weather_strategy_economic_dedup_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=3%" in service
    assert "MemoryMax=128M" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "telegram" not in service.lower()
    assert "outputs/weather_confirmed_transition_cycle6_v1" in service
    assert "outputs/weather_confirmed_rotation_cycle6_v1" in service


def test_dedup_path_timer_and_tmpfiles_are_isolated():
    path = (ROOT / "deploy/systemd/weather-strategy-economic-dedup-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-strategy-economic-dedup-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-strategy-economic-dedup-v1.conf").read_text().strip()
    assert "weather-strategy-economic-dedup-v1.service" in path
    assert "weather_confirmed_transition_cycle6_v1/state.json" in path
    assert "weather_confirmed_rotation_cycle6_v1/state.json" in path
    assert "OnCalendar=*:4/15" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/weather_strategy_economic_dedup_v1 0755 root root -"
