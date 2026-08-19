from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_service_is_bounded_read_only_and_network_isolated():
    unit = text("deploy/systemd/weather-product-read-model-v1.service")
    assert "PrivateNetwork=true" in unit
    assert "MemoryMax=64M" in unit
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/product_read_model_v1" in unit
    assert "outputs/unified_opportunity_lifecycle_v2/latest.json" in unit
    assert "outputs/paper_exposure_conflict_gate_v1/latest.json" in unit
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/paper_exposure_conflict_gate_v1/latest.json" in unit
    assert "notify_weather_ready_telegram" not in unit
    assert "order" not in unit.lower()


def test_path_and_timer_have_narrow_product_owner():
    path = text("deploy/systemd/weather-product-read-model-v1.path")
    timer = text("deploy/systemd/weather-product-read-model-v1.timer")
    assert path.count("PathChanged=") == 4
    assert "outputs/paper_exposure_conflict_gate_v1/latest.json" in path
    assert "Unit=weather-product-read-model-v1.service" in path
    assert "OnUnitActiveSec=5min" in timer
