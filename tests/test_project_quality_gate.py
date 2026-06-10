from pathlib import Path

from project_paths import BASE_DIR


def test_quality_gate_runs_hygiene_guards_before_deploy_smoke() -> None:
    script = (BASE_DIR / "scripts" / "project_quality_gate.sh").read_text(encoding="utf-8")
    expected = [
        "scripts/project_structure_guard.py",
        "scripts/local_project_structure_audit.py --fail-on-action-needed",
        "scripts/root_module_usage_audit.py --no-write --fail-on-missing-status",
        "scripts/root_module_relocation_plan.py --no-write --fail-on-broken-wrapper-targets",
        "scripts/root_module_dependency_migration_plan.py --no-write",
        "scripts/root_module_wrapper_lifecycle_plan.py --no-write --fail-on-missing-guard",
        "scripts/repo_hygiene_audit.py --fail-on-issues",
        "scripts/docs_inventory.py --no-write --fail-on-governance-gap",
        "scripts/tests_inventory.py --no-write --fail-on-governance-gap",
        "scripts/script_catalog_inventory.py --no-write --fail-on-uncataloged --fail-on-stale-catalog --fail-on-pattern-direct-review",
        "scripts/package_cleanup_review_plan.py --no-write --fail-on-review-rows",
        "scripts/reports_analysis_inventory.py --no-write --fail-on-governance-gap",
        "scripts/reports_analysis_archive_plan.py --no-write --fail-on-move-ready",
        "scripts/repo_hygiene_status_board.py --no-write --fail-on-blocker",
        "scripts/polymeteo_deploy_smoke.sh",
    ]

    positions = [script.index(item) for item in expected]

    assert positions == sorted(positions)
