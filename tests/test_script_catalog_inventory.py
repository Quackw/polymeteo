from __future__ import annotations

from pathlib import Path

from scripts import script_catalog_inventory as inventory


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_parse_direct_catalog_rows_reads_table_metadata(tmp_path: Path) -> None:
    catalog = tmp_path / "script-catalog.md"
    catalog.write_text(
        "\n".join(
            [
                "| Script path | Status | Owner | Safe to run? | Invoked by cron/systemd? | Notes |",
                "| --- | --- | --- | --- | --- | --- |",
                "| `scripts/money_weather_brain_smoke.sh` | active_entrypoint | ops/test | yes | no | Canonical smoke. |",
                "| `docs/not-script.md` | docs | docs | n/a | no | ignored |",
            ]
        ),
        encoding="utf-8",
    )

    rows = inventory.parse_direct_catalog_rows(catalog)

    assert rows["scripts/money_weather_brain_smoke.sh"]["status"] == "active_entrypoint"
    assert rows["scripts/money_weather_brain_smoke.sh"]["owner"] == "ops/test"
    assert "docs/not-script.md" not in rows


def test_classify_script_prefers_direct_then_runner_then_pattern() -> None:
    direct = {
        "scripts/build_city_status_board.py": {
            "status": "active_board",
            "owner": "ops",
            "safe_to_run": "yes",
            "cron_systemd": "yes",
            "note": "direct row wins over pattern",
        }
    }

    direct_row = inventory.classify_script(
        "scripts/build_city_status_board.py",
        direct_catalog=direct,
        runner_paths=set(),
    )
    runner_row = inventory.classify_script(
        "scripts/weather_brain_decision_board.py",
        direct_catalog={},
        runner_paths={"scripts/weather_brain_decision_board.py"},
    )
    pattern_row = inventory.classify_script(
        "scripts/refresh_city_history.py",
        direct_catalog={},
        runner_paths=set(),
    )
    unknown_row = inventory.classify_script(
        "scripts/mystery_tool.py",
        direct_catalog={},
        runner_paths=set(),
    )

    assert direct_row.coverage == "direct_catalog"
    assert direct_row.status == "active_board"
    assert runner_row.coverage == "runner_managed"
    assert runner_row.status == "active_runner_stage"
    assert pattern_row.coverage == "pattern_catalog"
    assert pattern_row.status == "pattern_build_or_refresh_tool"
    assert unknown_row.coverage == "uncataloged"
    assert unknown_row.status == "uncategorized_script"


def test_pattern_review_rows_flag_live_trading_adjacent_pattern_scripts() -> None:
    safe_pattern = inventory.ScriptInventoryRow(
        path="scripts/build_report.py",
        coverage="pattern_catalog",
        status="pattern_build_or_refresh_tool",
        owner="pattern",
        safe_to_run="case-by-case",
        cron_systemd="unknown",
        size_bytes=10,
        loc=1,
        note="",
    )
    risky_pattern = inventory.ScriptInventoryRow(
        path="scripts/build_trading_console.py",
        coverage="pattern_catalog",
        status="pattern_build_or_refresh_tool",
        owner="pattern",
        safe_to_run="case-by-case",
        cron_systemd="unknown",
        size_bytes=10,
        loc=1,
        note="",
    )
    direct_live = inventory.ScriptInventoryRow(
        path="scripts/polymeteo_2_0_intraday_auto_live.py",
        coverage="direct_catalog",
        status="live_capable_entrypoint",
        owner="ops/live-runtime",
        safe_to_run="no",
        cron_systemd="no",
        size_bytes=10,
        loc=1,
        note="Direct catalog row is already the stronger control.",
    )

    rows = inventory.build_pattern_review_rows([safe_pattern, risky_pattern, direct_live])

    assert [row.path for row in rows] == ["scripts/build_trading_console.py"]
    assert "trading" in rows[0].review_reason
    assert "direct catalog row" in rows[0].next_safe_step


def test_build_inventory_summarizes_coverage(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "script-catalog.md",
        "\n".join(
            [
                "| Script path | Status | Owner | Safe to run? | Invoked by cron/systemd? | Notes |",
                "| --- | --- | --- | --- | --- | --- |",
                "| `scripts/direct.py` | active_audit | ops | yes | no | Directly cataloged. |",
                "| `scripts/deleted.py` | stale | ops | no | no | Should be reported. |",
            ]
        ),
    )
    write(tmp_path / "scripts" / "thermal_core_live_micro_runner.sh", "run_py scripts/runner_stage.py\n")
    write(tmp_path / "scripts" / "direct.py", "")
    write(tmp_path / "scripts" / "runner_stage.py", "")
    write(tmp_path / "scripts" / "build_report.py", "")
    write(
        tmp_path / "scripts" / "build_trading_console.py",
        "\n".join(["print('x')"] * (inventory.LARGE_SCRIPT_LINES + 1)),
    )
    write(tmp_path / "scripts" / "mystery_tool.py", "")

    payload = inventory.build_inventory(
        tmp_path,
        tracked_files=[
            "docs/script-catalog.md",
            "scripts/thermal_core_live_micro_runner.sh",
            "scripts/direct.py",
            "scripts/runner_stage.py",
            "scripts/build_report.py",
            "scripts/build_trading_console.py",
            "scripts/mystery_tool.py",
        ],
    )

    assert payload["summary"]["tracked_scripts"] == 6
    assert payload["summary"]["total_script_loc"] == inventory.LARGE_SCRIPT_LINES + 2
    assert payload["summary"]["large_script_review_rows"] == 1
    assert payload["summary"]["huge_script_review_rows"] == 0
    assert payload["summary"]["largest_scripts"][0]["path"] == "scripts/build_trading_console.py"
    assert payload["summary"]["largest_scripts"][0]["loc"] == inventory.LARGE_SCRIPT_LINES + 1
    assert payload["summary"]["direct_catalog_entries"] == 2
    assert payload["summary"]["stale_direct_catalog_entries"] == 1
    assert payload["stale_direct_catalog_paths"] == ["scripts/deleted.py"]
    assert payload["summary"]["pattern_direct_review_rows"] == 1
    assert payload["pattern_direct_review_rows"][0]["path"] == "scripts/build_trading_console.py"
    assert payload["summary"]["by_coverage"] == {
        "direct_catalog": 1,
        "pattern_catalog": 2,
        "runner_managed": 1,
        "uncataloged": 2,
    }
    assert payload["summary"]["uncataloged"] == 2


def test_exit_code_can_fail_on_uncataloged_scripts() -> None:
    clean_payload = {"summary": {"uncataloged": 0}}
    dirty_payload = {"summary": {"uncataloged": 1}}

    assert inventory.exit_code_for(dirty_payload, fail_on_uncataloged=False) == 0
    assert inventory.exit_code_for(clean_payload, fail_on_uncataloged=True) == 0
    assert inventory.exit_code_for(dirty_payload, fail_on_uncataloged=True) == 1


def test_exit_code_can_fail_on_stale_catalog_entries() -> None:
    clean_payload = {"summary": {"uncataloged": 0, "stale_direct_catalog_entries": 0}}
    dirty_payload = {"summary": {"uncataloged": 0, "stale_direct_catalog_entries": 1}}

    assert inventory.exit_code_for(dirty_payload, fail_on_uncataloged=False, fail_on_stale_catalog=False) == 0
    assert inventory.exit_code_for(clean_payload, fail_on_uncataloged=False, fail_on_stale_catalog=True) == 0
    assert inventory.exit_code_for(dirty_payload, fail_on_uncataloged=False, fail_on_stale_catalog=True) == 1


def test_exit_code_can_fail_on_pattern_direct_review_rows() -> None:
    clean_payload = {"summary": {"pattern_direct_review_rows": 0}}
    dirty_payload = {"summary": {"pattern_direct_review_rows": 1}}

    assert inventory.exit_code_for(
        dirty_payload,
        fail_on_uncataloged=False,
        fail_on_pattern_direct_review=False,
    ) == 0
    assert inventory.exit_code_for(
        clean_payload,
        fail_on_uncataloged=False,
        fail_on_pattern_direct_review=True,
    ) == 0
    assert inventory.exit_code_for(
        dirty_payload,
        fail_on_uncataloged=False,
        fail_on_pattern_direct_review=True,
    ) == 1
