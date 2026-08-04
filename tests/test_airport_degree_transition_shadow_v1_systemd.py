from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_airport_transition_unit_is_isolated_shadow_only() -> None:
    service = (ROOT / "deploy/systemd/weather-airport-degree-transition-shadow-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-airport-degree-transition-shadow-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-airport-degree-transition-shadow-v1.conf").read_text()

    assert "build_airport_degree_transition_shadow_v1.py" in service
    assert "atomic_probability_passport/latest.json" in service
    assert "peak_timing_shadow_v2/state.json" in service
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=15%" in service
    assert "--journal-index" in service
    assert "--settlement-cache" in service
    assert "--official-weather-closeouts" in service
    assert "--atomic-archive-dir" in service
    assert "atomic_probability_passport/archive" in service
    assert "install -d -o 502 -g 50" in service
    assert "account_" not in service
    assert "telegram" not in service.lower()
    assert "orders.py" not in service
    assert "risk" not in service.lower()
    assert "Unit=weather-airport-degree-transition-shadow-v1.service" in timer
    assert "airport_degree_transition_shadow_v1" in tmpfiles
    assert "0755 502 50" in tmpfiles
