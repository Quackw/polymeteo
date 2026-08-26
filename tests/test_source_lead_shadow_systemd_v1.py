from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_source_lead_service_is_isolated_and_exact_inputs() -> None:
    service = (ROOT / "deploy/systemd/weather-source-lead-shadow-v1.service").read_text()
    assert "run_source_lead_shadow_v1.py" in service
    assert "source_divergence_shadow_v1/state.json" in service
    assert "transition_v2_natural_paper_bridge_v1/state.json" in service
    assert "source_lead_causal_model_v1/state.json" in service
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1" in service
    assert "live" not in service.lower()


def test_causal_model_producer_is_isolated_and_timers_are_deterministic() -> None:
    service = (ROOT / "deploy/systemd/weather-source-lead-causal-model-v1.service").read_text()
    producer_timer = (ROOT / "deploy/systemd/weather-source-lead-causal-model-v1.timer").read_text()
    consumer_timer = (ROOT / "deploy/systemd/weather-source-lead-shadow-v1.timer").read_text()
    assert "atomic_probability_passport/latest.json" in service
    assert "weather_source_authority_audit_v1/latest.json" in service
    assert "transition_trading_v2_shadow_model_registry_v1.json" in service
    assert "transition_trading_v2_frozen_history_profiles_v1.json" in service
    assert "source_lead_causal_model_v1" in service
    assert "live" not in service.lower()
    assert "After=" not in service
    assert "OnCalendar=*-*-* *:*:20" in producer_timer
    assert "OnCalendar=*-*-* *:*:50" in consumer_timer
    assert "OnUnitInactiveSec" not in consumer_timer
