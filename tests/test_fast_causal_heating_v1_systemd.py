from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_fast_observer_is_bounded_and_has_no_trading_permissions():
    service = (ROOT / "deploy/systemd/weather-fast-causal-heating-v1.service").read_text()
    assert "build_fast_causal_heating_v1.py" in service
    assert "MemoryMax=128M" in service
    assert "EnvironmentFile=" not in service
    assert "telegram" not in service.lower()
    assert "--live" not in service


def test_forward_service_is_offline_bounded_and_isolated():
    service = (ROOT / "deploy/systemd/weather-fast-causal-heating-forward-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-fast-causal-heating-forward-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-fast-causal-heating-forward-v1.timer").read_text()
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "EnvironmentFile=" not in service
    assert "fast_causal_heating_v1/state.json" in path
    assert "station_max_jump_forward_cohort_v1/state.json" in path
    assert "OnCalendar=*:13/15" in timer


def test_tmpfiles_and_cli_imports():
    assert (ROOT / "deploy/tmpfiles/weather-fast-causal-heating-v1.conf").read_text().strip().endswith("0755 root root -")
    assert (ROOT / "deploy/tmpfiles/weather-fast-causal-heating-forward-v1.conf").read_text().strip().endswith("0755 root root -")
    for script in ("build_fast_causal_heating_v1.py", "build_fast_causal_heating_forward_v1.py"):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "work" / script), "--help"], cwd=ROOT.parent, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


def test_fast_wu_lane_has_canonical_bounded_twelve_station_unit():
    service = (ROOT / "deploy/systemd/weather-wu-fast-current.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-wu-fast-current.timer").read_text()

    assert "capture_wu_fast_current.py --limit 12 --timeout 10" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=15%" in service
    assert "OnUnitActiveSec=60s" in timer
