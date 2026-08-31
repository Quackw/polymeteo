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


def test_truth_gate_defers_changed_inputs_inside_minimum_interval(
    monkeypatch, tmp_path: Path
) -> None:
    source = tmp_path / "input.jsonl"
    source.write_text("{}\n")
    audit = tmp_path / "audit.py"
    audit.write_text("pass\n")
    state = tmp_path / "state.json"
    monkeypatch.setattr(gate, "input_paths", lambda: [source])
    monkeypatch.setattr(gate.time, "time", lambda: 1_000.0)

    assert gate.run(audit=audit, state=state, min_interval_sec=3600) == "inputs_changed_run"
    source.write_text("{}\n{}\n")
    monkeypatch.setattr(gate.time, "time", lambda: 1_600.0)
    assert gate.run(audit=audit, state=state, min_interval_sec=3600) == "changed_deferred"


def test_truth_gate_runs_changed_inputs_after_minimum_interval(
    monkeypatch, tmp_path: Path
) -> None:
    source = tmp_path / "input.jsonl"
    source.write_text("{}\n")
    audit = tmp_path / "audit.py"
    audit.write_text("pass\n")
    state = tmp_path / "state.json"
    monkeypatch.setattr(gate, "input_paths", lambda: [source])
    monkeypatch.setattr(gate.time, "time", lambda: 1_000.0)

    gate.run(audit=audit, state=state, min_interval_sec=3600)
    source.write_text("{}\n{}\n")
    monkeypatch.setattr(gate.time, "time", lambda: 4_601.0)
    assert gate.run(audit=audit, state=state, min_interval_sec=3600) == "inputs_changed_run"
