from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_gate_service_is_bounded_network_isolated_and_cannot_reach_executor_secrets():
    unit = text("deploy/systemd/weather-paper-exposure-conflict-gate-v1.service")
    assert "PrivateNetwork=true" in unit
    assert "MemoryMax=64M" in unit
    assert "CPUQuota=3%" in unit
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/paper_exposure_conflict_gate_v1" in unit
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in unit
    assert "--initialize" not in unit


def test_gate_watches_both_external_paper_sources_and_has_bounded_fallback_timer():
    path = text("deploy/systemd/weather-paper-exposure-conflict-gate-v1.path")
    timer = text("deploy/systemd/weather-paper-exposure-conflict-gate-v1.timer")
    assert path.count("PathChanged=") == 2
    assert "outputs/operator_paper_portfolio_v1/latest.json" in path
    assert "outputs/STRATEGY_LEDGER.json" in path
    assert "OnUnitActiveSec=2min" in timer
