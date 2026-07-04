from __future__ import annotations

from pathlib import Path

from scripts import script_bloat_review_plan as plan
from scripts import script_catalog_inventory as inventory


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_priority_and_review_type_for_large_scripts() -> None:
    runner_huge = {
        "path": "scripts/weather_brain_decision_board.py",
        "status": "active_runner_stage",
        "coverage": "runner_managed",
        "cron_systemd": "yes",
        "safe_to_run": "yes, via runner",
        "loc": inventory.HUGE_SCRIPT_LINES + 1,
    }
    live_large = {
        "path": "scripts/polymeteo_2_0_intraday_auto_live.py",
        "status": "live_capable_entrypoint",
        "coverage": "direct_catalog",
        "cron_systemd": "no",
        "safe_to_run": "no, operator only",
        "loc": inventory.LARGE_SCRIPT_LINES + 1,
    }
    research_large = {
        "path": "scripts/build_big_report.py",
        "status": "pattern_build_or_refresh_tool",
        "coverage": "pattern_catalog",
        "cron_systemd": "unknown",
        "safe_to_run": "case-by-case",
        "loc": inventory.LARGE_SCRIPT_LINES + 1,
    }

    assert plan.priority_for(runner_huge) == 1
    assert plan.review_type_for(runner_huge) == "active_runner_script_split_review"
    assert plan.priority_for(live_large) == 4
    assert plan.review_type_for(live_large) == "live_or_tg_adjacent_split_review"
    assert plan.priority_for(research_large) == 5
    assert plan.review_type_for(research_large) == "research_bloat_review"


def test_plan_row_filters_small_scripts() -> None:
    small = {
        "path": "scripts/small.py",
        "status": "active_audit",
        "coverage": "direct_catalog",
        "owner": "ops",
        "safe_to_run": "yes",
        "cron_systemd": "no",
        "loc": inventory.LARGE_SCRIPT_LINES - 1,
        "size_bytes": 10,
    }
    large = {
        **small,
        "path": "scripts/large.py",
        "loc": inventory.LARGE_SCRIPT_LINES,
    }

    assert plan.plan_row(small) is None
    row = plan.plan_row(large)

    assert row is not None
    assert row.path == "scripts/large.py"
    assert row.review_type == "active_script_split_review"
    assert "focused tests" in row.required_evidence


def test_plan_row_filters_reviewed_large_scripts() -> None:
    reviewed = {
        "path": "scripts/weather_brain_go_no_go_control_board.py",
        "status": "active_runner_stage",
        "coverage": "runner_managed",
        "owner": "ops",
        "safe_to_run": "yes, via runner",
        "cron_systemd": "yes",
        "loc": inventory.LARGE_SCRIPT_LINES,
        "size_bytes": 10,
    }
    unreviewed = {
        **reviewed,
        "path": "scripts/weather_brain_new_large_surface.py",
    }

    assert plan.plan_row(reviewed) is None
    assert plan.plan_row(unreviewed) is not None


def test_plan_row_filters_reviewed_vps_health_board() -> None:
    reviewed = {
        "path": "scripts/vps_health_board.py",
        "status": "active_board",
        "coverage": "direct_catalog",
        "owner": "ops",
        "safe_to_run": "yes",
        "cron_systemd": "yes",
        "loc": inventory.LARGE_SCRIPT_LINES,
        "size_bytes": 10,
    }

    assert plan.plan_row(reviewed) is None


def test_plan_row_filters_reviewed_thermal_candidate_generator() -> None:
    reviewed = {
        "path": "scripts/thermal_core_candidate_generator.py",
        "status": "active_runner_stage",
        "coverage": "runner_managed",
        "owner": "runner",
        "safe_to_run": "yes, via runner",
        "cron_systemd": "yes",
        "loc": inventory.LARGE_SCRIPT_LINES,
        "size_bytes": 10,
    }

    assert plan.plan_row(reviewed) is None


def test_build_review_plan_orders_priority_then_size(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "script-catalog.md", "")
    write(tmp_path / "scripts" / "thermal_core_live_micro_runner.sh", "run_py scripts/runner_stage.py\n")
    write(tmp_path / "scripts" / "runner_stage.py", "\n".join("x = 1" for _ in range(1601)))
    write(tmp_path / "scripts" / "build_big_report.py", "\n".join("x = 1" for _ in range(1000)))
    write(tmp_path / "scripts" / "small.py", "\n".join("x = 1" for _ in range(20)))

    payload = plan.build_review_plan(
        tmp_path,
        tracked_files=[
            "docs/script-catalog.md",
            "scripts/thermal_core_live_micro_runner.sh",
            "scripts/runner_stage.py",
            "scripts/build_big_report.py",
            "scripts/small.py",
        ],
    )

    assert payload["summary"]["review_rows"] == 2
    assert payload["summary"]["huge_review_rows"] == 1
    assert payload["summary"]["large_review_rows"] == 2
    assert payload["summary"]["top_candidate"] == "scripts/runner_stage.py"
    assert payload["rows"][0]["priority"] == 1
    assert payload["rows"][0]["review_type"] == "active_runner_script_split_review"
    assert payload["rows"][1]["path"] == "scripts/build_big_report.py"
    assert payload["summary"]["next_action"].startswith("review priority 1 script")


def test_build_review_plan_tracks_reviewed_large_scripts_without_queueing(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "script-catalog.md", "")
    write(
        tmp_path / "scripts" / "weather_brain_go_no_go_control_board.py",
        "\n".join("x = 1" for _ in range(inventory.LARGE_SCRIPT_LINES)),
    )
    write(
        tmp_path / "scripts" / "weather_brain_new_large_surface.py",
        "\n".join("x = 1" for _ in range(inventory.LARGE_SCRIPT_LINES)),
    )

    payload = plan.build_review_plan(
        tmp_path,
        tracked_files=[
            "docs/script-catalog.md",
            "scripts/weather_brain_go_no_go_control_board.py",
            "scripts/weather_brain_new_large_surface.py",
        ],
    )

    assert payload["summary"]["review_rows"] == 1
    assert payload["summary"]["reviewed_large_rows"] == 1
    assert payload["rows"][0]["path"] == "scripts/weather_brain_new_large_surface.py"


def test_exit_code_can_fail_on_review_rows() -> None:
    clean_payload = {"summary": {"review_rows": 0}}
    dirty_payload = {"summary": {"review_rows": 2}}

    assert plan.exit_code_for(dirty_payload, fail_on_review_rows=False) == 0
    assert plan.exit_code_for(clean_payload, fail_on_review_rows=True) == 0
    assert plan.exit_code_for(dirty_payload, fail_on_review_rows=True) == 1
