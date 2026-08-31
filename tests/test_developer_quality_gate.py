from pathlib import Path
import hashlib
import json
import subprocess


ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "scripts" / "developer_quality_gate.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "developer-quality.yml"
DEPLOY_SMOKE = ROOT / "scripts" / "polymeteo_deploy_smoke.sh"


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


def test_deploy_smoke_compiles_canonical_package_paths() -> None:
    text = DEPLOY_SMOKE.read_text(encoding="utf-8")

    assert "trading/project_auto_trading_bot.py" in text
    assert "monitoring/project_dry_run_recorder.py" in text
    assert "  project_auto_trading_bot.py" not in text


def test_github_workflow_runs_full_suite_without_deploy() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "bash scripts/developer_quality_gate.sh full" in text
    assert "requirements/dev.txt" in text
    assert "codex/github-integration-20260831" in text
    assert "secrets." not in text
    assert "systemctl" not in text
    assert "ssh " not in text


def test_required_offline_contracts_are_in_git_not_only_local_ignored_files() -> None:
    paths = [
        "config/transition_trading_v2.json",
        "config/transition_v2_value_policy_v1.json",
        "config/settlement_source_identity_47_markets_v1.json",
    ]
    subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", *paths],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    for path in paths:
        assert isinstance(json.loads((ROOT / path).read_text()), dict)


def test_clean_clone_contains_every_frozen_model_and_economy_artifact() -> None:
    contract = json.loads(
        (ROOT / "config/polymeteo_stabilization_freeze_v1.json").read_text()
    )
    assert len(contract["protected_artifacts"]) == 20
    for row in contract["protected_artifacts"]:
        path = ROOT / row["path"]
        assert path.is_file(), row["path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"], row["path"]
