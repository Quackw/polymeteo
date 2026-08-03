from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-project-paper-accounting-v1.service"
TIMER = ROOT / "deploy/systemd/weather-project-paper-accounting-v1.timer"


def test_accounting_unit_is_paper_only_and_network_isolated() -> None:
    text = SERVICE.read_text(encoding="utf-8")
    assert "PrivateNetwork=true" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectSystem=strict" in text
    assert "MemoryMax=384M" in text
    assert "reconcile_telegram_paper_portfolio.py" in text
    assert "build_project_paper_master_ledger.py" in text
    for forbidden in ("live", "telegram_watcher", "orders", "risk"):
        assert f"/{forbidden}" not in text


def test_accounting_timer_is_bounded() -> None:
    text = TIMER.read_text(encoding="utf-8")
    assert "OnCalendar=*:06,16,26,36,46,56" in text
    assert "Persistent=true" in text
