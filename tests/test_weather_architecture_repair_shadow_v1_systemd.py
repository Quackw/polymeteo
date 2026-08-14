from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_architecture_repair_service_is_non_networked_bounded_and_non_monetary() -> None:
    text = (ROOT / "deploy/systemd/weather-architecture-repair-shadow-v1.service").read_text()
    assert "PrivateNetwork=true" in text
    assert "CPUQuota=5%" in text
    assert "MemoryMax=160M" in text
    assert "TimeoutStartSec=180" in text
    assert "--source-authority /opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in text
    assert "--atomic-archive-dir /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/archive" in text
    assert "/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/archive" in text
    assert "After=weather-source-authority-audit-v1.service weather-peak-timing-shadow.service" in text
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in text
    assert "--send" not in text
    assert "telegram" not in text.lower()
    assert "order" not in next(line for line in text.splitlines() if line.startswith("ExecStart="))


def test_path_and_timer_only_trigger_the_observer() -> None:
    path = (ROOT / "deploy/systemd/weather-architecture-repair-shadow-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-architecture-repair-shadow-v1.timer").read_text()
    authority_service = (ROOT / "deploy/systemd/weather-source-authority-audit-v1.service").read_text()
    assert "OnSuccess=weather-architecture-repair-shadow-v1.service weather-reprice-strategy-lab-v1.service" in authority_service
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in path
    assert "Unit=weather-architecture-repair-shadow-v1.service" in path
    assert "Unit=weather-architecture-repair-shadow-v1.service" in timer
    assert "Persistent=true" in timer


def test_tmpfiles_owns_only_the_new_shadow_output_directory() -> None:
    text = (ROOT / "deploy/tmpfiles/weather-architecture-repair-shadow-v1.conf").read_text().strip()
    assert text == "d /opt/weather-hunt/new-chat/outputs/weather_architecture_repair_shadow_v1 0755 root root -"
