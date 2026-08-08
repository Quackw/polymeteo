from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_operator_digest_has_narrow_notification_only_contract() -> None:
    service = (ROOT / "deploy/systemd/weather-paper-operator-digest.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-paper-operator-digest.timer").read_text()
    assert "publish_paper_operator_digest.py --send" in service
    assert "POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED=true" in service
    assert "POLYMETEO_LIVE_TRADING_ENABLED" not in service
    assert "POLYMETEO_AUTO_BOT" not in service
    assert "orders" not in service.lower()
    assert "risk" not in service.lower()
    assert "MemoryMax=96M" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/paper_operator_digest" in service
    assert "Unit=weather-paper-operator-digest.service" in timer
