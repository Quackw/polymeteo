import importlib.util
import sys
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "run_peak_shift_watch_cycle.py"
SPEC = importlib.util.spec_from_file_location("run_peak_shift_watch_cycle", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def executable(path, exit_code):
    path.write_text(f"raise SystemExit({exit_code})\n", encoding="utf-8")


def test_auxiliary_failure_does_not_stop_later_observations(tmp_path):
    source = tmp_path / "source.py"
    auxiliary = tmp_path / "aux.py"
    downstream = tmp_path / "downstream.py"
    executable(source, 0)
    executable(auxiliary, 2)
    executable(downstream, 0)
    steps = [
        MODULE.Step("source", source, role="source"),
        MODULE.Step("aux", auxiliary, role="auxiliary"),
        MODULE.Step("downstream", downstream),
    ]

    result = MODULE.run_cycle(steps, root=tmp_path, report_path=tmp_path / "report.json")

    assert result["status"] == "degraded"
    assert [row["name"] for row in result["pipeline"]] == ["source", "aux", "downstream"]
    assert result["pipeline"][-1]["status"] == "ok"
    assert result["auxiliary_failure_blocks_source_capture"] is False


def test_source_failure_is_never_green_and_still_runs_diagnostics(tmp_path):
    source = tmp_path / "source.py"
    diagnostic = tmp_path / "diagnostic.py"
    executable(source, 1)
    executable(diagnostic, 0)
    result = MODULE.run_cycle(
        [MODULE.Step("source", source, role="source"), MODULE.Step("diagnostic", diagnostic)],
        root=tmp_path,
        report_path=tmp_path / "report.json",
    )
    assert result["status"] == "error"
    assert result["source_failures"] == ["source"]
    assert result["pipeline"][-1]["status"] == "ok"
