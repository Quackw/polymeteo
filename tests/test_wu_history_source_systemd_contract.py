from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-wu-history-source-shadow.service"
TIMER = ROOT / "deploy/systemd/weather-wu-history-source-shadow.timer"


def test_wu_source_service_is_paper_only_and_resource_bounded():
    text = SERVICE.read_text(encoding="utf-8")

    assert "refresh_wu_history_source_snapshot.py" in text
    assert "CPUQuota=15%" in text
    assert "MemoryMax=256M" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectSystem=strict" in text
    assert "RuntimeDirectory=weather-wu-history-source" in text
    assert "/run/weather-wu-history-source/refresh.lock" in text
    assert "/run/lock/weather-wu-history-source-shadow.lock" not in text
    assert "--executor-root /opt/weather-hunt/new-chat" in text
    assert "ReadOnlyPaths=/opt/weather-hunt/new-chat" in text
    assert "--executor-root /opt/polymeteo_executor" not in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/wu_history_source" in text
    assert "telegram" not in text.lower()
    assert "orders" not in text.lower()
    assert "risk" not in text.lower()


def test_wu_source_timer_is_slow_and_persistent():
    text = TIMER.read_text(encoding="utf-8")

    assert "OnCalendar=*:03,18,33,48" in text
    assert "RandomizedDelaySec=20" in text
    assert "Persistent=true" in text
    assert "WantedBy=timers.target" in text
