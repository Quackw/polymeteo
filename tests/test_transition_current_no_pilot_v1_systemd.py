from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_service_isolated_and_has_no_order_or_telegram_inputs() -> None:
    service = (ROOT / "deploy/systemd/weather-transition-current-no-pilot-v1.service").read_text()
    assert "NoNewPrivileges=true" in service
    assert "ProtectSystem=strict" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/transition_current_no_pilot_v1" in service
    assert "PrivateNetwork=true" not in service
    assert "/opt/polymeteo_executor/.env" in service
    assert "--state /opt/weather-hunt/new-chat/outputs/transition_current_no_pilot_v1/state.json" in service


def test_path_and_timer_target_only_the_pilot() -> None:
    path = (ROOT / "deploy/systemd/weather-transition-current-no-pilot-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-transition-current-no-pilot-v1.timer").read_text()
    assert "source_lead_causal_model_v1/state.json" in path
    assert "Unit=weather-transition-current-no-pilot-v1.service" in path
    assert "OnUnitActiveSec=5min" in timer
