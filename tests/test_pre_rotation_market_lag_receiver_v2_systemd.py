from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_v2_service_is_bounded_offline_and_paper_only():
    service = (ROOT / "deploy/systemd/weather-pre-rotation-market-lag-receiver-v2.service").read_text()
    assert "build_pre_rotation_market_lag_receiver_v2.py" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "telegram" not in service.lower()


def test_v1_is_closeout_only_and_v2_has_independent_schedule():
    v1_service = (ROOT / "deploy/systemd/weather-pre-rotation-market-lag-receiver-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-pre-rotation-market-lag-receiver-v2.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-pre-rotation-market-lag-receiver-v2.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-pre-rotation-market-lag-receiver-v2.conf").read_text().strip()
    assert "--closeout-only" in v1_service
    assert "weather-pre-rotation-market-lag-receiver-v2.service" in path
    assert "OnCalendar=*:13/15" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/pre_rotation_market_lag_receiver_v2 0755 root root -"
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "work/build_pre_rotation_market_lag_receiver_v2.py"), "--help"],
        cwd=ROOT.parent, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
