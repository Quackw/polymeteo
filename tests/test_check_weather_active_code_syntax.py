from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "work" / "check_weather_active_code_syntax.py"


def test_checks_runtime_relative_work_tree(tmp_path: Path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "valid.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "ok: 1 files" in result.stdout


def test_fails_closed_when_runtime_tree_is_empty(tmp_path: Path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "found no Python files" in result.stderr
