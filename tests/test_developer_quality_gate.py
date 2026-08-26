from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "scripts" / "developer_quality_gate.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "developer-quality.yml"


def test_developer_gate_is_portable_and_non_runtime() -> None:
    text = GATE.read_text(encoding="utf-8")

    assert "local_project_structure_audit.py" not in text
    assert "polymeteo_deploy_smoke.sh" not in text
    assert "git ls-files --error-unmatch .env" in text
    assert "repo_hygiene_audit.py --fail-on-issues" in text
    assert "script_catalog_inventory.py" in text
    assert "python polymeteo_unified.py" not in text


def test_github_workflow_has_read_only_permissions_and_uses_gate() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "permissions:\n  contents: read" in text
    assert "bash scripts/developer_quality_gate.sh" in text
    assert "pull_request:" in text
    assert "workflow_dispatch:" in text
    assert "actions/checkout@v7" in text
    assert "actions/setup-python@v7" in text
