from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_python_release_closure.py"


def run(
    tmp_path: Path,
    project: Path,
    roots: str,
    fallback: Path | None = None,
    tracked: str | None = None,
):
    root_file = tmp_path / "roots.txt"
    root_file.write_text(roots, encoding="utf-8")
    command = [sys.executable, str(SCRIPT), "--project-root", str(project), "--roots", str(root_file)]
    if fallback:
        command += ["--fallback-root", str(fallback)]
    if tracked is not None:
        tracked_file = tmp_path / "tracked.txt"
        tracked_file.write_text(tracked, encoding="utf-8")
        command += ["--tracked-files", str(tracked_file)]
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    return completed, json.loads(completed.stdout)


def test_proves_recursive_import_and_dynamic_path(tmp_path: Path):
    project = tmp_path / "project"
    (project / "work").mkdir(parents=True)
    (project / "work" / "root.py").write_text(
        'from pathlib import Path\nfrom work import helper\nWORK = Path("work")\nCHILD = WORK / "child.py"\n',
        encoding="utf-8",
    )
    (project / "work" / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project / "work" / "child.py").write_text("VALUE = 2\n", encoding="utf-8")

    completed, payload = run(tmp_path, project, "work/root.py\n")

    assert completed.returncode == 0
    assert payload["status"] == "PROVEN"
    assert payload["closure_count"] == 3


def test_reports_fallback_only_and_missing(tmp_path: Path):
    project = tmp_path / "project"
    fallback = tmp_path / "fallback"
    (project / "work").mkdir(parents=True)
    (fallback / "work").mkdir(parents=True)
    (project / "work" / "root.py").write_text(
        'from work import runtime_only\nimport work.absent\n', encoding="utf-8"
    )
    (fallback / "work" / "runtime_only.py").write_text("VALUE = 1\n", encoding="utf-8")

    completed, payload = run(tmp_path, project, "work/root.py\n", fallback)

    assert completed.returncode == 1
    assert payload["status"] == "PARTIAL"
    assert payload["fallback_only"] == ["work/runtime_only.py"]
    assert payload["missing"] == ["work/absent.py"]


def test_tracked_manifest_prevents_untracked_file_from_proving_release(tmp_path: Path):
    project = tmp_path / "project"
    fallback = tmp_path / "fallback"
    (project / "work").mkdir(parents=True)
    (fallback / "work").mkdir(parents=True)
    (project / "work" / "root.py").write_text('from work import helper\n', encoding="utf-8")
    (project / "work" / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (fallback / "work" / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")

    completed, payload = run(
        tmp_path,
        project,
        "work/root.py\n",
        fallback,
        tracked="work/root.py\n",
    )

    assert completed.returncode == 1
    assert payload["fallback_only"] == ["work/helper.py"]


def test_follows_release_local_bare_import_and_lowercase_work_path(tmp_path: Path):
    project = tmp_path / "project"
    (project / "work").mkdir(parents=True)
    (project / "work" / "root.py").write_text(
        'from weather_csv_io import read_csv_snapshot\nwork = project / "work"\n'
        'STEP = work / "build_child.py"\n',
        encoding="utf-8",
    )
    (project / "work" / "weather_csv_io.py").write_text(
        "def read_csv_snapshot(): return []\n", encoding="utf-8"
    )
    (project / "work" / "build_child.py").write_text("VALUE = 1\n", encoding="utf-8")

    completed, payload = run(tmp_path, project, "work/root.py\n")

    assert completed.returncode == 0
    assert payload["status"] == "PROVEN"
    assert payload["closure_count"] == 3
