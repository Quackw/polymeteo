from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-wu-source-reconciliation-v1.service"
TIMER = ROOT / "deploy/systemd/weather-wu-source-reconciliation-v1.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-wu-source-reconciliation-v1.conf"


def test_service_is_read_only_measurement_and_fail_open_for_paper():
    text = SERVICE.read_text(encoding="utf-8")
    assert "build_wu_source_reconciliation_v1.py" in text
    assert "PrivateNetwork=true" in text
    assert "CPUQuota=5%" in text
    assert "MemoryMax=96M" in text
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/wu_source_reconciliation_v1" in text
    assert "single_owner" not in text
    assert "paper_entry" not in text
    assert "telegram" not in text.lower()


def test_timer_and_tmpfiles_are_bounded():
    timer = TIMER.read_text(encoding="utf-8")
    assert "OnCalendar=*:12,42" in timer
    assert "Persistent=true" in timer
    assert TMPFILES.read_text(encoding="utf-8") == (
        "d /opt/weather-hunt/state/server68/outputs/wu_source_reconciliation_v1 "
        "0755 root root -\n"
    )
