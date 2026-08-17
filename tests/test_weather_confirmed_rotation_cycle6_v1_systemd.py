from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_rotation_service_is_bounded_offline_and_paper_only():
    service = (ROOT / "deploy/systemd/weather-confirmed-rotation-cycle6-v1.service").read_text()
    assert "build_weather_confirmed_rotation_cycle6_v1.py" in service
    assert "weather_confirmed_rotation_cycle6_v1.json" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "MemoryMax=128M" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "telegram" not in service.lower()


def test_rotation_path_timer_and_tmpfiles_are_isolated():
    path = (ROOT / "deploy/systemd/weather-confirmed-rotation-cycle6-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-confirmed-rotation-cycle6-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-confirmed-rotation-cycle6-v1.conf").read_text().strip()
    assert "weather-confirmed-rotation-cycle6-v1.service" in path
    assert "OnCalendar=*:7/15" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/weather_confirmed_rotation_cycle6_v1 0755 root root -"


def test_rotation_imports_by_absolute_path_outside_repo(tmp_path):
    script = ROOT / "work/build_weather_confirmed_rotation_cycle6_v1.py"
    result = subprocess.run(
        [sys.executable, "-B", str(script), "--help"], cwd=tmp_path,
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "leadership rotation" in result.stdout
