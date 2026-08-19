from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_city_passport_service_is_offline_bounded_and_read_only() -> None:
    service = (ROOT / "deploy/systemd/weather-city-passport-v2.service").read_text()
    assert "build_city_passport_v2.py" in service
    assert "PrivateNetwork=true" in service
    assert "ProtectSystem=strict" in service
    assert "CPUQuota=2%" in service
    assert "MemoryMax=64M" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs\n" in service
    assert "/root/.ssh" in service
    assert "telegram" not in service.lower()
    assert "order" not in service.lower()


def test_city_passport_path_and_timer_are_bounded_refresh_only() -> None:
    path = (ROOT / "deploy/systemd/weather-city-passport-v2.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-city-passport-v2.timer").read_text()
    assert "config/city_passport_v2.json" in path
    assert "config/peak_timing_profiles.json" in path
    assert "docs/control_cases/city_dna_audit_v1.json" in path
    assert "weather-city-passport-v2.service" in path
    assert "OnCalendar=*-*-* 02:16:00" in timer
    assert "Persistent=true" in timer


def test_atomic_service_reads_passport_without_making_it_a_condition() -> None:
    service = (ROOT / "deploy/systemd/weather-station-max-jump-atomic-v1.service").read_text()
    assert "--city-passport /opt/weather-hunt/new-chat/outputs/city_passport_v2/latest.json" in service
    assert "/opt/weather-hunt/new-chat/outputs/city_passport_v2/latest.json" in next(
        line for line in service.splitlines() if line.startswith("ReadOnlyPaths=")
    )
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/city_passport_v2/latest.json" not in service
