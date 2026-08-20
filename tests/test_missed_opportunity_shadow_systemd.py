from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-missed-opportunity-shadow.service"
TIMER = ROOT / "deploy/systemd/weather-missed-opportunity-shadow.timer"


def test_missed_opportunity_service_is_bounded_paper_shadow_only() -> None:
    text = SERVICE.read_text(encoding="utf-8")
    assert "POLYMETEO_LIVE_TRADING_ENABLED=false" in text
    assert "POLYMETEO_AUTO_BOT_ENABLED=false" in text
    assert "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false" in text
    assert "MemoryMax=256M" in text
    assert "build_missed_opportunity_shadow_v1.py" in text
    assert "--ledger" in text and "--state" in text and "--projection" in text
    assert (
        "ReadOnlyPaths=/opt/weather-hunt/new-chat/work/build_missed_opportunity_shadow_v1.py "
        "/opt/weather-hunt/new-chat/outputs/airport_degree_transition_shadow_v1/journal "
        "/opt/weather-hunt/new-chat/outputs/pair_market_settlement_cache.json"
    ) in text
    assert (
        "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/missed_opportunity_shadow_v1"
    ) in text
    assert "project_auto_trading_bot" not in text


def test_missed_opportunity_timer_is_slow_and_persistent() -> None:
    text = TIMER.read_text(encoding="utf-8")
    assert "OnUnitActiveSec=15min" in text
    assert "Persistent=true" in text
