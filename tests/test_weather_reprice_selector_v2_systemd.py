from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-reprice-selector-v2.service"
PATH_UNIT = ROOT / "deploy/systemd/weather-reprice-selector-v2.path"
TIMER = ROOT / "deploy/systemd/weather-reprice-selector-v2.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-reprice-selector-v2.conf"


def test_service_is_read_only_paper_selector_without_network_or_credentials() -> None:
    text = SERVICE.read_text(encoding="utf-8")
    assert "PrivateNetwork=true" in text
    assert "ProtectSystem=strict" in text
    assert "NoNewPrivileges=true" in text
    assert "CPUQuota=5%" in text
    assert "MemoryMax=512M" in text
    assert "MemorySwapMax=128M" in text
    assert "TimeoutStartSec=180" in text
    assert "/opt/weather-hunt/new-chat/outputs/weather_reprice_selector_v2/run.lock" in text
    assert "/run/weather-reprice-selector-v2" not in text
    assert "ExecStartPre=" not in text
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in text
    assert "weather_reprice_strategy_lab_v1/state.json" in text
    assert "weather_reprice_selector_v2/state.json" in text
    assert "EnvironmentFile=" not in text
    assert "--send" not in text
    assert "--initialize" not in text


def test_path_follows_lab_state_and_timer_is_only_backstop() -> None:
    path = PATH_UNIT.read_text(encoding="utf-8")
    timer = TIMER.read_text(encoding="utf-8")
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/weather_reprice_strategy_lab_v1/state.json" in path
    assert "Unit=weather-reprice-selector-v2.service" in path
    assert "OnCalendar=*-*-* *:04,19,34,49:30" in timer
    assert "Persistent=true" in timer
    assert "Unit=weather-reprice-selector-v2.service" in timer


def test_selector_must_be_initialized_explicitly_and_owns_only_its_output() -> None:
    service = SERVICE.read_text(encoding="utf-8")
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/weather_reprice_selector_v2/state.json" in service
    assert TMPFILES.read_text(encoding="utf-8").strip() == (
        "d /opt/weather-hunt/new-chat/outputs/weather_reprice_selector_v2 0755 root root -"
    )
