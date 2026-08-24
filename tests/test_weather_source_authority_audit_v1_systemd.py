from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_source_authority_service_is_bounded_local_and_non_monetary() -> None:
    text = (ROOT / "deploy/systemd/weather-source-authority-audit-v1.service").read_text()
    assert "OnSuccess=weather-architecture-repair-shadow-v1.service" in text
    assert "PrivateNetwork=true" in text
    assert "CPUQuota=5%" in text
    assert "TimeoutStartSec=180" in text
    assert "MemoryMax=160M" in text
    assert "PYTHONPATH=/opt/weather-hunt/new-chat" in text
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in text
    command = next(line for line in text.splitlines() if line.startswith("ExecStart="))
    assert "--send" not in command
    assert "--fail-on-non-proven" not in command
    assert "order" not in command


def test_source_authority_path_and_timer_target_only_the_audit() -> None:
    path = (ROOT / "deploy/systemd/weather-source-authority-audit-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-source-authority-audit-v1.timer").read_text()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in path
    assert "Unit=weather-source-authority-audit-v1.service" in path
    assert "Unit=weather-source-authority-audit-v1.service" in timer
    assert "Persistent=true" in timer


def test_source_authority_is_chained_only_after_atomic_completion() -> None:
    atomic = (ROOT / "deploy/systemd/weather-atomic-probability-passport.service").read_text()
    on_success = next(line for line in atomic.splitlines() if line.startswith("OnSuccess="))
    assert "weather-source-authority-audit-v1.service" in on_success


def test_source_authority_tmpfiles_owns_only_its_output_directory() -> None:
    text = (ROOT / "deploy/tmpfiles/weather-source-authority-audit-v1.conf").read_text().strip()
    assert text == "d /opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1 0755 root root -"
