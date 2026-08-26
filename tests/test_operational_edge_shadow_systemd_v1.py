from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_operational_edge_shadow_is_isolated_bounded_and_registered_as_shadow() -> None:
    service = (ROOT / "deploy/systemd/weather-operational-edge-shadow-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-operational-edge-shadow-v1.timer").read_text()
    assert "run_operational_edge_shadow_v1.py" in service
    assert "--divergence-state" in service
    assert "source_divergence_shadow_v1/state.json" in service
    assert "--model-card-state" in service
    assert "source_lead_causal_model_v1/state.json" in service
    assert "station_max_jump_atomic_v1/captures" not in service
    assert "MemoryMax=160M" in service
    assert "CPUQuota=10%" in service
    assert "OnUnitInactiveSec=2min" in timer
    for forbidden in ("--live", "telegram", "place-order", "owner_replacement"):
        assert forbidden not in service.lower()
