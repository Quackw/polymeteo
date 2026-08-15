from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_cycle5_service_is_offline_bounded_and_has_no_live_surface():
    service = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5.service").read_text()
    assert "build_weather_exact_next_degree_cycle5.py" in service
    assert "weather_exact_next_degree_cycle5.json" in service
    assert "build_pre_reached_next_degree_flip_shadow_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "MemoryMax=128M" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/weather_exact_next_degree_cycle5" in service
    assert "EnvironmentFile=" not in service
    assert "--send" not in service


def test_cycle5_path_timer_and_tmpfiles_are_narrow():
    path = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-exact-next-degree-cycle5.conf").read_text().strip()
    assert "atomic_probability_passport/latest.json" in path
    assert "weather_architecture_repair_shadow_v1/latest.json" in path
    assert "Unit=weather-exact-next-degree-cycle5.service" in path
    assert "Unit=weather-exact-next-degree-cycle5.service" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/weather_exact_next_degree_cycle5 0755 root root -"


def test_overlapping_cycle4_and_pre_reached_units_are_closeout_only():
    cycle4 = (ROOT / "deploy/systemd/weather-reprice-strategy-lab-v1.service").read_text()
    pre_reached = (ROOT / "deploy/systemd/weather-pre-reached-next-degree-flip-shadow-v1.service").read_text()
    assert "--closeout-only" in cycle4
    assert "--closeout-only" in pre_reached


def test_cycle5_script_imports_when_invoked_by_absolute_path_outside_repo(tmp_path):
    script = ROOT / "work/build_weather_exact_next_degree_cycle5.py"
    result = subprocess.run(
        [sys.executable, str(script), "--help"], cwd=tmp_path,
        text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr
