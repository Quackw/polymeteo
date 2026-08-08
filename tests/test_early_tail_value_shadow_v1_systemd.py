from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_early_tail_observer_is_network_isolated_and_shadow_only() -> None:
    service = (ROOT / "deploy/systemd/weather-early-tail-value-shadow-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-early-tail-value-shadow-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-early-tail-value-shadow-v1.conf").read_text()

    assert "build_early_tail_value_shadow_v1.py" in service
    assert "source_aligned_v12_shadow/journal" in service
    assert "pair_market_settlement_cache.json" in service
    assert "early_tail_value_shadow_v1.json" in service
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=128M" in service
    assert "CPUQuota=10%" in service
    assert "telegram" not in service.lower()
    assert "orders.py" not in service
    assert "risk" not in service.lower()
    assert "Unit=weather-early-tail-value-shadow-v1.service" in timer
    assert "early_tail_value_shadow_v1" in tmpfiles
