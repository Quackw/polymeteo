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
    assert "OnUnitInactiveSec=10min" in timer
    assert "OnCalendar=" not in timer
    atomic_service = (
        ROOT / "deploy/systemd/weather-atomic-probability-passport.service"
    ).read_text()
    assert "OnSuccess=weather-airport-degree-transition-shadow-v1.service" in atomic_service
    assert "OnSuccess=weather-project-paper-accounting-v1.service" in service
    assert "After=weather-atomic-probability-passport.service" in service
    assert "After=weather-atomic-probability-passport.service weather-peak-timing-shadow.service" not in service
    accounting_service = (
        ROOT / "deploy/systemd/weather-project-paper-accounting-v1.service"
    ).read_text()
    assert "OnSuccess=weather-paper-evidence-health.service" in accounting_service
    assert "airport_degree_transition_shadow_v1" in tmpfiles
    assert "0755 502 50" in tmpfiles


def test_wu_transition_evidence_keeps_existing_limits_and_uses_index() -> None:
    service = (ROOT / "deploy/systemd/weather-wu-transition-evidence.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-wu-transition-evidence.timer").read_text()

    assert "build_wu_transition_evidence.py" in service
    assert "--index-name wu_transition_evidence_index.json" in service
    assert "MemoryMax=256M" in service
    assert "CPUQuota=40%" in service
    assert "TimeoutStartSec=5min" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs" in service
    assert "telegram" not in service.lower()
    assert "orders.py" not in service
    assert "OnUnitActiveSec=30min" in timer
    assert "Persistent=true" in timer
    assert "Unit=weather-wu-transition-evidence.service" in timer
