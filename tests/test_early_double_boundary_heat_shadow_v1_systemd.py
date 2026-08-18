from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_double_boundary_service_is_offline_bounded_and_isolated():
    service = (ROOT / "deploy/systemd/weather-early-double-boundary-heat-shadow-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-early-double-boundary-heat-shadow-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-early-double-boundary-heat-shadow-v1.timer").read_text()
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "MemoryMax=128M" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "fast_causal_heating_v1/state.json" in path
    assert "station_max_jump_forward_cohort_v1/state.json" in path
    assert "OnCalendar=*:14/15" in timer


def test_double_boundary_tmpfiles_and_cli_import():
    tmpfiles = ROOT / "deploy/tmpfiles/weather-early-double-boundary-heat-shadow-v1.conf"
    assert tmpfiles.read_text().strip().endswith("0755 root root -")
    script = ROOT / "work/build_early_double_boundary_heat_shadow_v1.py"
    result = subprocess.run([sys.executable, "-B", str(script), "--help"], cwd=ROOT.parent, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_double_boundary_contract_keeps_live_surfaces_disabled():
    contract = (ROOT / "config/early_double_boundary_heat_shadow_v1.json").read_text()
    assert '"orders_sent": false' in contract
    assert '"telegram_sent": false' in contract
    assert '"live_changed": false' in contract
    assert '"risk_changed": false' in contract
