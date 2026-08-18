from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_hko_replacement_service_is_paper_only_and_resource_bounded():
    service = (ROOT / "deploy/systemd/weather-hko-transition-replacement-paper-v1.service").read_text()
    assert "build_hko_transition_replacement_paper_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=128M" in service
    assert "CPUQuota=4%" in service
    assert "/opt/polymeteo_executor/.env" in service
    assert "--closeout-only" not in service


def test_hko_replacement_timer_and_tmpfiles_are_scoped():
    timer = (ROOT / "deploy/systemd/weather-hko-transition-replacement-paper-v1.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-hko-transition-replacement-paper-v1.conf").read_text().strip()
    assert "Unit=weather-hko-transition-replacement-paper-v1.service" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/hko_transition_replacement_paper_v1 0755 root root -"
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "work/build_hko_transition_replacement_paper_v1.py"), "--help"],
        cwd=ROOT.parent, capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "--initialize" in result.stdout and "--closeout-only" in result.stdout
