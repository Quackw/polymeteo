from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_service_is_offline_bounded_and_paper_only():
    service = (ROOT / "deploy/systemd/weather-weather-first-adaptive-bridge-v1.service").read_text()
    assert "build_weather_first_adaptive_bridge_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "telegram" not in service.lower()


def test_path_timer_tmpfiles_and_import():
    path = (ROOT / "deploy/systemd/weather-weather-first-adaptive-bridge-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-weather-first-adaptive-bridge-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-weather-first-adaptive-bridge-v1.conf").read_text().strip()
    assert "weather-weather-first-adaptive-bridge-v1.service" in path
    assert "station_max_jump_forward_cohort_v1/state.json" in path
    assert "OnCalendar=*:11/15" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/weather_first_adaptive_bridge_v1 0755 root root -"
    result = subprocess.run([sys.executable, "-B", str(ROOT / "work/build_weather_first_adaptive_bridge_v1.py"), "--help"], cwd=ROOT.parent, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
