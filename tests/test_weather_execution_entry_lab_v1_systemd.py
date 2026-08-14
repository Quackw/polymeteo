from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-execution-entry-lab-v1.service"
PATH_UNIT = ROOT / "deploy/systemd/weather-execution-entry-lab-v1.path"
TIMER = ROOT / "deploy/systemd/weather-execution-entry-lab-v1.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-execution-entry-lab-v1.conf"


def test_service_has_no_network_credentials_or_order_authority() -> None:
    text = SERVICE.read_text()
    assert "PrivateNetwork=true" in text
    assert "ProtectSystem=strict" in text
    assert "NoNewPrivileges=true" in text
    assert "CPUQuota=3%" in text
    assert "MemoryMax=128M" in text
    assert "MemorySwapMax=32M" in text
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in text
    assert "EnvironmentFile=" not in text
    assert "--send" not in text
    assert "--initialize" not in text
    assert "POLYMETEO_LIVE" not in text
    assert "AUTO_BOT" not in text
    assert "telegram" not in text.lower()


def test_service_reads_only_selector_atomic_and_contract() -> None:
    text = SERVICE.read_text()
    assert "weather_reprice_selector_v2/latest.json" in text
    assert "atomic_probability_passport/latest.json" in text
    assert "weather_execution_entry_lab_v1/state.json" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/weather_execution_entry_lab_v1" in text
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/weather_execution_entry_lab_v1/state.json" in text


def test_path_and_timer_are_bounded_backstops() -> None:
    path = PATH_UNIT.read_text()
    timer = TIMER.read_text()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/weather_reprice_selector_v2/latest.json" in path
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in path
    assert "OnCalendar=*-*-* *:08,23,38,53:30" in timer
    assert "Persistent=true" in timer
    assert "Unit=weather-execution-entry-lab-v1.service" in path
    assert "Unit=weather-execution-entry-lab-v1.service" in timer


def test_tmpfiles_owns_only_dedicated_output() -> None:
    assert TMPFILES.read_text().strip() == (
        "d /opt/weather-hunt/new-chat/outputs/weather_execution_entry_lab_v1 0755 root root -"
    )
