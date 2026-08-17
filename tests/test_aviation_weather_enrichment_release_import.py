from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "aviation_weather_enrichment.py"
)


def test_absolute_script_entrypoint_imports_release_core_outside_project(tmp_path: Path):
    completed = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "--help"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "ModuleNotFoundError" not in completed.stderr
