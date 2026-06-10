from pathlib import Path

from scripts import repo_hygiene_audit as audit


def test_untracked_operational_detection_ignores_generated_outputs() -> None:
    assert audit.is_untracked_operational("scripts/repair/fix_truth.py") is True
    assert audit.is_untracked_operational("project_new_helper.py") is True
    assert audit.is_untracked_operational("reports/analysis/generated.md") is False
    assert audit.is_untracked_operational("data/state.json") is False


def test_tracked_generated_reason_respects_governance_allowlist() -> None:
    assert audit.tracked_generated_reason("reports/analysis/generated.json") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("reports/analysis/README.md") is None
    assert audit.tracked_generated_reason("local_artifacts/README.md") is None
    assert audit.tracked_generated_reason("local_artifacts/random_dump.md") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("data-passive/day_state.json") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("passive/snapshot.json") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("var/runtime.sqlite") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason(".cache/provider/raw.json") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("archive/runtime_artifacts/old.log") == "tracked generated/runtime path"
    assert audit.tracked_generated_reason("reports/analysis/source_repair_status_2026-04-28.md") is None
    assert (
        audit.tracked_generated_reason("reports/analysis/parallel_consensus_verification_summary.md")
        == "tracked generated/runtime path"
    )
    assert audit.tracked_generated_reason("foo/__pycache__/bar.pyc") == "tracked generated file suffix"


def test_parse_catalog_and_module_status_paths(tmp_path: Path) -> None:
    catalog = tmp_path / "script-catalog.md"
    catalog.write_text(
        "| Script path | Status |\n"
        "| --- | --- |\n"
        "| `scripts/repo_hygiene_audit.py` | active_audit |\n"
        "| `docs/not-a-script.md` | docs |\n",
        encoding="utf-8",
    )
    modules = tmp_path / "module-status.md"
    modules.write_text(
        "| Module | Status |\n"
        "| --- | --- |\n"
        "| `project_paths.py` | active_helper |\n"
        "| `scripts/not-module.py` | active |\n",
        encoding="utf-8",
    )

    assert audit.parse_catalog_script_paths(catalog) == {"scripts/repo_hygiene_audit.py"}
    assert audit.parse_module_status_paths(modules) == {"project_paths.py"}


def test_parse_runner_invoked_script_paths(tmp_path: Path) -> None:
    runner = tmp_path / "runner.sh"
    runner.write_text(
        "run_py scripts/weather_brain_decision_board.py\n"
        "run_py scripts/thermal_core_paper_order_closeout.py\n"
        "echo run_py scripts/not_actually_invoked.py\n",
        encoding="utf-8",
    )

    assert audit.parse_runner_invoked_script_paths(runner) == {
        "scripts/weather_brain_decision_board.py",
        "scripts/thermal_core_paper_order_closeout.py",
    }


def test_infer_uncataloged_script_status_is_planning_only() -> None:
    assert audit.infer_uncataloged_script_status("scripts/backfill/fix_truth.py") == "repair_backfill"
    assert audit.infer_uncataloged_script_status("scripts/deploy/sync_vps.sh") == "deploy_helper"
    assert audit.infer_uncataloged_script_status("scripts/weather_brain_gap_repair_board.py") == "repair_tool"
    assert audit.infer_uncataloged_script_status("scripts/build_city_status_board.py") == "diagnostic_board_or_audit"
    assert audit.infer_uncataloged_script_status("scripts/history_scraper.py") == "data_collection_or_migration"
    assert audit.infer_uncataloged_script_status("scripts/mystery_tool.py") == "uncategorized_script"


def test_pattern_catalog_status_covers_documented_bulk_rules() -> None:
    assert audit.pattern_catalog_status("scripts/build_city_status_board.py") == "pattern_build_or_refresh_tool"
    assert audit.pattern_catalog_status("scripts/refresh_city_history.py") == "pattern_build_or_refresh_tool"
    assert audit.pattern_catalog_status("scripts/polymeteo_source_upgrade_package.py") == "pattern_build_or_refresh_tool"
    assert audit.pattern_catalog_status("scripts/update_city_shadow_journal.py") == "pattern_shadow_journal_update"
    assert audit.pattern_catalog_status("scripts/ltac_forecast_cycle.py") == "pattern_ltac_operational_tool"
    assert audit.pattern_catalog_status("scripts/polymeteo_2_0_model_readiness.py") == "pattern_polymeteo2_shadow_or_research"
    assert audit.pattern_catalog_status("scripts/polymeteo_city_quality_analysis.py") == "pattern_city_quality_analysis"
    assert audit.pattern_catalog_status("scripts/polymeteo_temperature_calibration_analysis.py") == "pattern_temperature_analysis"
    assert audit.pattern_catalog_status("scripts/thermal_core_closeout_monitor.py") == "pattern_thermal_core_research_tool"
    assert audit.pattern_catalog_status("scripts/iem_asos_shadow_compare.py") == "pattern_iem_asos_maintenance"
    assert audit.pattern_catalog_status("scripts/edge_radar_regime_miner.py") == "pattern_edge_radar_research"
    assert audit.pattern_catalog_status("scripts/quant_intel/liquidity_profiler.py") == "pattern_script_package_module"
    assert audit.pattern_catalog_status("scripts/source_quality_audit.py") == "pattern_diagnostic_board_or_audit"
    assert audit.pattern_catalog_status("scripts/city_repair_worklist.py") == "pattern_diagnostic_board_or_audit"
    assert audit.pattern_catalog_status("scripts/mystery_tool.py") is None


def test_exit_code_for_can_fail_on_hygiene_issues() -> None:
    payload = {"summary": {"issues": 1}}

    assert audit.exit_code_for(payload, fail_on_issues=False) == 0
    assert audit.exit_code_for(payload, fail_on_issues=True) == 1
    assert audit.exit_code_for({"summary": {"issues": 0}}, fail_on_issues=True) == 0
