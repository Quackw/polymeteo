from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_source_lead_service_is_isolated_and_exact_inputs() -> None:
    service = (ROOT / "deploy/systemd/weather-source-lead-shadow-v1.service").read_text()
    assert "run_source_lead_shadow_v1.py" in service
    assert "source_divergence_shadow_v1/state.json" in service
    assert "transition_v2_natural_paper_bridge_v1/state.json" in service
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1" in service
    assert "live" not in service.lower()
