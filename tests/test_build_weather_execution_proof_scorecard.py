from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "build_weather_execution_proof_scorecard.py"
)


def load_module():
    spec = importlib.util.spec_from_file_location("execution_proof_scorecard_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_read_csv_accepts_large_historical_evidence_field(tmp_path: Path):
    path = tmp_path / "proof.csv"
    evidence = "x" * 200_000
    path.write_text("id,evidence\n1," + evidence + "\n", encoding="utf-8")

    rows = load_module().read_csv(path)

    assert rows == [{"id": "1", "evidence": evidence}]
