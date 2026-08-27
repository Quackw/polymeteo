from __future__ import annotations

from pathlib import Path

from scripts import run_weather_brain_truth_audit_if_inputs_changed as gate


def test_truth_gate_skips_unchanged_inputs(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "input.jsonl"
    source.write_text("{}\n")
    audit = tmp_path / "audit.py"
    audit.write_text("from pathlib import Path\nPath(__file__ + '.ran').write_text('yes')\n")
    state = tmp_path / "state.json"
    monkeypatch.setattr(gate, "input_paths", lambda: [source])

    assert gate.run(audit=audit, state=state) == "inputs_changed_run"
    assert gate.run(audit=audit, state=state) == "unchanged_skip"


def test_truth_gate_runs_after_input_change(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "input.jsonl"
    source.write_text("{}\n")
    audit = tmp_path / "audit.py"
    audit.write_text("pass\n")
    state = tmp_path / "state.json"
    monkeypatch.setattr(gate, "input_paths", lambda: [source])

    gate.run(audit=audit, state=state)
    source.write_text("{}\n{}\n")
    assert gate.run(audit=audit, state=state) == "inputs_changed_run"
