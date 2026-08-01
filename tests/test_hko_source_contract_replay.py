from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from work.replay_hko_source_contract import DEFAULT_CASES, replay


def test_all_five_hko_source_contract_cases_pass() -> None:
    cases = json.loads(DEFAULT_CASES.read_text(encoding="utf-8"))
    payload = replay(cases)

    assert payload["summary"] == {
        "cases": 5,
        "passed": 5,
        "failed": 0,
        "official_final_cases": 3,
        "pending_official_cases": 1,
    }
    assert all(row["checks"]["vhhh_is_context_only"] for row in payload["rows"])


def test_hko_replay_runs_from_tmp(tmp_path: Path) -> None:
    json_output = tmp_path / "replay.json"
    md_output = tmp_path / "replay.md"
    result = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "work" / "replay_hko_source_contract.py"),
            "--json-output",
            str(json_output),
            "--md-output",
            str(md_output),
        ],
        cwd="/tmp",
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(json_output.read_text(encoding="utf-8"))["summary"]["passed"] == 5
    assert "July 31 remains a preserved pending case" in md_output.read_text(encoding="utf-8")
