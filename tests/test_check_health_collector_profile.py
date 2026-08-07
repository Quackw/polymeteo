from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_root_wrapper_selects_active_collector_release(tmp_path: Path) -> None:
    wrapper_root = tmp_path / "executor"
    wrapper_root.mkdir()
    shutil.copy2(ROOT / "check_health.sh", wrapper_root / "check_health.sh")

    release = tmp_path / "release"
    (release / "runtime").mkdir(parents=True)
    release_health = release / "scripts" / "bin" / "check_health.sh"
    release_health.parent.mkdir(parents=True)
    release_health.write_text(
        "#!/bin/bash\n"
        "printf '%s\\n' \"$POLYMETEO_RUNTIME_DIR\" \"$POLYMETEO_HEALTH_REPO_ROOT\" \"$POLYMETEO_HEALTH_PROFILE\"\n",
        encoding="utf-8",
    )
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    systemctl = fake_bin / "systemctl"
    systemctl.write_text(
        "#!/bin/bash\n"
        "echo 'PYTHONUNBUFFERED=1 POLYMETEO_SERVER_SAFE_MODE=collector POLYMETEO_LIVE_TRADING_ENABLED=false'\n",
        encoding="utf-8",
    )
    systemctl.chmod(0o755)

    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env['PATH']}"
    env["POLYMETEO_CURRENT_RELEASE_DIR"] = str(release)
    result = subprocess.run(
        ["bash", str(wrapper_root / "check_health.sh")],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.stdout.splitlines() == [
        str(release / "runtime"),
        str(release),
        "collector",
    ]


def test_collector_profile_requires_fresh_runtime_but_not_legacy_preview(
    tmp_path: Path,
) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    process_script = tmp_path / "polymeteo_unified.py"
    shutil.copyfile("/bin/sleep", process_script)
    process_script.chmod(0o755)
    process = subprocess.Popen([str(process_script), "30"])
    try:
        now = datetime.now(timezone.utc).isoformat()
        (runtime / "polymeteo.pid").write_text(str(process.pid), encoding="utf-8")
        (runtime / "polymeteo_healthcheck.txt").write_text(
            f"{now}\nstatus=ok\npid={process.pid}\nminute_runtime_status=healthy\n",
            encoding="utf-8",
        )
        (runtime / "polymeteo_minute_state.json").write_text(
            json.dumps(
                {
                    "overall_status": "healthy",
                    "issues": {},
                    "sources": {
                        "metar_pipeline": {
                            "health_state": "healthy",
                            "status": "fresh",
                            "age_seconds": 1,
                            "current_mode": "noaa_primary",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        (runtime / "polytrade_signals.json").write_text(
            json.dumps({"generated_at_utc": now, "city_count": 48}),
            encoding="utf-8",
        )
        fake_bin = tmp_path / "fake-bin"
        fake_bin.mkdir()
        fake_ps = fake_bin / "ps"
        fake_ps.write_text(
            "#!/bin/bash\n"
            "printf '%s %s %s\\n' \"$FAKE_PROCESS_PID\" python "
            "'/active/polymeteo_unified.py'\n"
            "printf '%s %s %s\\n' 999999 python "
            "'/active/weather_storm_context_shadow.py --station-source /active/polymeteo_unified.py'\n",
            encoding="utf-8",
        )
        fake_ps.chmod(0o755)
        env = os.environ.copy()
        env.update(
            {
                "FAKE_PROCESS_PID": str(process.pid),
                "PATH": f"{fake_bin}:{env['PATH']}",
                "POLYMETEO_RUNTIME_DIR": str(runtime),
                "POLYMETEO_HEALTH_REPO_ROOT": str(tmp_path),
                "POLYMETEO_HEALTH_PROFILE": "collector",
            }
        )
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/bin/check_health.sh")],
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Process count: 1" in result.stdout
        assert "Preview gate: not applicable in collector-only health profile" in result.stdout
        assert "Detailed health: OK" in result.stdout
    finally:
        process.terminate()
        process.wait(timeout=5)
