from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_v2_service_is_offline_bounded_and_reads_atomic_evidence() -> None:
    service = (ROOT / "deploy/systemd/weather-terminal-reached-receiver-shadow-v2.service").read_text()
    assert "build_terminal_reached_receiver_shadow_v2.py" in service
    assert "terminal_reached_receiver_shadow_v2.json" in service
    assert "weather_architecture_repair_shadow_v1/latest.json" in service
    assert "atomic_probability_passport/latest.json" in service
    assert "official_weather_closeouts/latest.json" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=3%" in service
    assert "MemoryMax=96M" in service
    assert "ProtectSystem=strict" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/terminal_reached_receiver_shadow_v2" in service
    assert "EnvironmentFile=" not in service
    assert "--send" not in service


def test_v2_path_timer_and_tmpfiles_are_narrow() -> None:
    path = (ROOT / "deploy/systemd/weather-terminal-reached-receiver-shadow-v2.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-terminal-reached-receiver-shadow-v2.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-terminal-reached-receiver-shadow-v2.conf").read_text().strip()
    assert "weather_architecture_repair_shadow_v1/latest.json" in path
    assert "atomic_probability_passport/latest.json" in path
    assert "official_weather_closeouts/latest.json" in path
    assert "Unit=weather-terminal-reached-receiver-shadow-v2.service" in path
    assert "Unit=weather-terminal-reached-receiver-shadow-v2.service" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/terminal_reached_receiver_shadow_v2 0755 root root -"
