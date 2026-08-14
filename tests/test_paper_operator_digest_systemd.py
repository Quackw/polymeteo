from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_operator_digest_has_narrow_notification_only_contract() -> None:
    service = (ROOT / "deploy/systemd/weather-paper-operator-digest.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-paper-operator-digest.timer").read_text()
    forward_timer = (
        ROOT / "deploy/systemd/weather-source-aligned-v12-forward-score.timer"
    ).read_text()
    assert "publish_paper_operator_digest.py --send" in service
    assert "POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED=true" in service
    assert "POLYMETEO_OPERATOR_CHANNEL_MODE=paper_model_signals_only" in service
    assert "Environment=PYTHONPATH=/opt/weather-hunt/new-chat" in service
    assert "outputs/atomic_probability_passport/latest.json" in service
    assert "outputs/source_aligned_v12_forward_score" in service
    for forbidden in (
        "outputs/official_weather_closeouts",
        "outputs/operator_paper_portfolio_v1",
        "outputs/project_paper_accounting",
        "outputs/airport_degree_transition_shadow_v1",
    ):
        assert forbidden not in service
    assert "POLYMETEO_LIVE_TRADING_ENABLED" not in service
    assert "POLYMETEO_AUTO_BOT" not in service
    assert "orders" not in service.lower()
    assert "risk" not in service.lower()
    assert "MemoryMax=192M" in service
    assert "Requires=weather-paper-evidence-health.service" in service
    assert "Wants=weather-paper-evidence-health.service" not in service
    after = next(line for line in service.splitlines() if line.startswith("After="))
    for dependency in (
        "weather-paper-evidence-health.service",
        "weather-atomic-probability-passport.service",
        "weather-source-aligned-v12-forward-score.service",
    ):
        assert dependency in after
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/paper_operator_digest" in service
    assert "Unit=weather-paper-operator-digest.service" in timer
    assert "OnBootSec=" not in timer
    assert "Persistent=false" in timer
    assert (
        "OnCalendar=*-*-* *:02,03,07,08,12,13,17,18,22,23,27,28,32,33,37,38,42,43,47,48,52,53,57,58:30"
        in timer
    )
    assert (
        "OnCalendar=*-*-* *:00,05,10,15,20,25,30,35,40,45,50,55:00"
        in forward_timer
    )
    assert "RandomizedDelaySec=5" in timer
    assert "AccuracySec=10s" in timer


def test_signal_schedule_covers_every_v12_case_before_expiry() -> None:
    shadow = {4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59}
    forward = {0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55}
    first = {2, 7, 12, 17, 22, 27, 32, 37, 42, 47, 52, 57}
    retry = {3, 8, 13, 18, 23, 28, 33, 38, 43, 48, 53, 58}

    assert forward == {(minute + 1) % 60 for minute in shadow}
    assert first == {(minute + 3) % 60 for minute in shadow}
    assert retry == {(minute + 4) % 60 for minute in shadow}
    # Both :30 timers plus their bounded delay remain inside the six-minute
    # validity window even for a selection created at the minute boundary.
    assert 3 * 60 + 45 < 360
    assert 4 * 60 + 45 < 360


def test_primary_chat_has_one_scheduled_sender() -> None:
    systemd = ROOT / "deploy/systemd"
    senders = []
    for path in systemd.glob("*.service"):
        text = path.read_text()
        if "--send" in text and (
            "publish_paper_operator_digest.py" in text
            or "polymeteo_deadman_monitor.py" in text
        ):
            senders.append(path.name)
    assert set(senders) == {"weather-paper-operator-digest.service"}
