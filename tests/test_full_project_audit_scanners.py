from pathlib import Path

from scripts.full_project_audit_scanners import (
    env_example_vars,
    file_info,
    is_runtime_like,
    purpose_for,
    rel_files_under,
    requirements,
    scan_env_vars,
)


def test_path_classification_and_runtime_detection(tmp_path: Path):
    sample = tmp_path / "docs" / "a.md"
    sample.parent.mkdir(parents=True)
    sample.write_text("x", encoding="utf-8")
    info = file_info(tmp_path, "docs/a.md", tracked=True)
    assert info.purpose == "docs"
    assert info.size == 1
    assert is_runtime_like("runtime/x.json")
    assert purpose_for("scripts/a.py") == "code"
    assert rel_files_under("docs", ["docs/a.md", "tests/x.py"]) == ["docs/a.md"]


def test_env_and_requirements_scanners(tmp_path: Path):
    env_file = tmp_path / ".env.example"
    env_file.write_text("FOO=1\n# X\nBAR = 2\n", encoding="utf-8")
    req_file = tmp_path / "requirements.txt"
    req_file.write_text("pandas==1.0\nnumpy>=2\n", encoding="utf-8")
    code = tmp_path / "script.py"
    code.write_text("import os\nx=os.getenv('FOO')\ny=os.environ['BAR']\n", encoding="utf-8")

    assert env_example_vars(tmp_path) == {"FOO", "BAR"}
    assert requirements(tmp_path) == {"pandas", "numpy"}
    assert scan_env_vars(code) == {"FOO", "BAR"}
