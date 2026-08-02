import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "refresh_wu_history_source_snapshot.py"
SPEC = importlib.util.spec_from_file_location("wu_source_producer", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_validate_cache_preserves_missing_rows_as_statuses():
    summary = MODULE.validate_cache({
        "cities": {
            "SAEZ": {
                "target_local_date": "2026-08-01",
                "confirm_status": "current_day_summary_open",
                "source_confirmed_intraday": True,
            },
            "EGLC": {
                "target_local_date": "2026-08-02",
                "confirm_status": "row_missing",
                "source_confirmed_intraday": False,
            },
        }
    })

    assert summary["stations"] == 2
    assert summary["statuses"] == {
        "current_day_summary_open": 1,
        "row_missing": 1,
    }
    assert summary["source_confirmed_intraday"] == 1


def test_atomic_publish_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "wu.json"
    MODULE.atomic_json(path, {"cities": {"SAEZ": {}}})

    assert json.loads(path.read_text(encoding="utf-8"))["cities"] == {
        "SAEZ": {}
    }
    assert not list(tmp_path.glob(".wu.json.*"))


def test_producer_cli_starts_from_tmp(tmp_path):
    result = subprocess.run(
        [sys.executable, str(PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--executor-root" in result.stdout
    assert "--output" in result.stdout
