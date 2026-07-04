from __future__ import annotations

from pathlib import Path

from scripts import tests_inventory as inventory


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_category_for_core_test_types() -> None:
    assert inventory.category_for("tests/test_project_quality_gate.py") == "governance"
    assert inventory.category_for("tests/test_weather_brain_board.py") == "weather_brain"
    assert inventory.category_for("tests/test_thermal_core_runner.py") == "thermal_core"
    assert inventory.category_for("tests/test_polymarket_client.py") == "market_trading"
    assert inventory.category_for("tests/test_root_module_usage_audit.py") == "repo_structure"
    assert inventory.category_for("tests/test_repo_hygiene_audit.py") == "governance"
    assert inventory.category_for("tests/test_source_truth.py") == "source_truth"
    assert inventory.category_for("tests/test_city_quality.py") == "city_station"


def test_parse_test_counts_captures_functions_and_classes(tmp_path: Path) -> None:
    write(
        tmp_path / "tests" / "test_sample.py",
        "def helper():\n    pass\n\n"
        "def test_one():\n    pass\n\n"
        "class TestThing:\n    def test_two(self):\n        pass\n",
    )

    assert inventory.parse_test_counts(tmp_path / "tests" / "test_sample.py") == (2, 1)


def test_build_inventory_summarizes_tests_and_governance(tmp_path: Path) -> None:
    required = sorted(inventory.REQUIRED_GOVERNANCE_TESTS)
    for path in required:
        write(tmp_path / path, "def test_required():\n    pass\n")
    write(
        tmp_path / "tests" / "test_weather_brain_big.py",
        "\n".join(["def test_many():", "    pass"] * (inventory.LARGE_TEST_LINES // 2 + 1)),
    )

    payload = inventory.build_inventory(
        tmp_path,
        tracked_files=[*required, "tests/test_weather_brain_big.py"],
    )
    summary = payload["summary"]

    assert summary["tests"] == len(required) + 1
    assert summary["governance_missing"] == []
    assert summary["large_test_review_rows"] == 1
    assert summary["huge_test_review_rows"] == 0
    assert summary["largest_tests"][0]["path"] == "tests/test_weather_brain_big.py"
    assert summary["by_category"]["governance"] == len(required)
    assert summary["by_category"]["weather_brain"] == 1


def test_reviewed_large_tests_do_not_count_as_active_review(tmp_path: Path) -> None:
    reviewed_path = "tests/test_vps_health_board.py"
    unreviewed_path = "tests/test_weather_brain_new_large_surface.py"
    big_test = "\n".join(["def test_many():", "    pass"] * (inventory.LARGE_TEST_LINES // 2 + 1))
    write(tmp_path / reviewed_path, big_test)
    write(tmp_path / unreviewed_path, big_test)

    payload = inventory.build_inventory(
        tmp_path,
        tracked_files=[reviewed_path, unreviewed_path],
    )
    summary = payload["summary"]
    by_path = {row["path"]: row for row in payload["rows"]}

    assert summary["large_test_review_rows"] == 1
    assert summary["reviewed_large_test_rows"] == 1
    assert by_path[reviewed_path]["recommended_action"] == "keep_reviewed_large_test_file"
    assert by_path[unreviewed_path]["recommended_action"] == "review_large_test_file"


def test_runtime_focus_diagnostics_is_reviewed_large_test() -> None:
    action, note = inventory.recommended_action_for(
        path="tests/test_weather_brain_paper_trade_simulator_runtime_focus_diagnostics.py",
        category="weather_brain",
        loc=inventory.LARGE_TEST_LINES,
    )

    assert action == "keep_reviewed_large_test_file"
    assert "already reviewed" in note


def test_exit_code_can_fail_on_governance_gap() -> None:
    clean_payload = {"summary": {"governance_missing": []}}
    dirty_payload = {"summary": {"governance_missing": ["tests/test_project_quality_gate.py"]}}

    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=False) == 0
    assert inventory.exit_code_for(clean_payload, fail_on_governance_gap=True) == 0
    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=True) == 1
