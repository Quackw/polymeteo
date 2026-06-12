from __future__ import annotations

from pathlib import Path

from scripts import package_cleanup_review_plan as plan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_priority_and_review_type_for_cleanup_candidates() -> None:
    huge = {
        "path": "legacy/huge.py",
        "layer": "legacy_implementation",
        "loc": 1700,
        "risk_flags": "huge_module",
        "recommended_action": "review_for_split_or_catalog_owner",
    }
    orphan = {
        "path": "legacy/orphan.py",
        "layer": "legacy_implementation",
        "loc": 20,
        "risk_flags": "no_import_references, legacy_archive_candidate_review",
        "recommended_action": "review_legacy_archive_or_delete",
    }
    experiment_orphan = {
        "path": "experiments/orphan_probe.py",
        "layer": "experiment_implementation",
        "loc": 20,
        "risk_flags": "no_import_references, experiment_archive_candidate_review",
        "recommended_action": "review_experiment_archive_or_delete",
    }
    active_large = {
        "path": "forecast/big.py",
        "layer": "active_forecast",
        "loc": 900,
        "risk_flags": "large_module",
        "recommended_action": "review_large_module",
    }

    assert plan.priority_for(huge) == 1
    assert plan.review_type_for(huge) == "split_or_owner_review"
    assert plan.priority_for(orphan) == 2
    assert plan.review_type_for(orphan) == "legacy_orphan_review"
    assert plan.priority_for(experiment_orphan) == 3
    assert plan.review_type_for(experiment_orphan) == "experiment_orphan_review"
    assert plan.priority_for(active_large) == 5
    assert plan.review_type_for(active_large) == "active_large_module_review"


def test_plan_row_filters_non_review_actions() -> None:
    assert plan.plan_row({"recommended_action": "keep_active"}) is None
    row = plan.plan_row(
        {
            "path": "legacy/orphan.py",
            "package": "legacy",
            "layer": "legacy_implementation",
            "loc": 20,
            "import_reference_count": 0,
            "risk_flags": "no_import_references, legacy_archive_candidate_review",
            "recommended_action": "review_legacy_archive_or_delete",
        }
    )

    assert row is not None
    assert row.review_type == "legacy_orphan_review"
    assert "reference audit" in row.next_safe_step
    assert "rg import/text references" in row.required_evidence

    experiment_row = plan.plan_row(
        {
            "path": "experiments/orphan_probe.py",
            "package": "experiments",
            "layer": "experiment_implementation",
            "loc": 20,
            "import_reference_count": 0,
            "risk_flags": "no_import_references, experiment_archive_candidate_review",
            "recommended_action": "review_experiment_archive_or_delete",
        }
    )

    assert experiment_row is not None
    assert experiment_row.review_type == "experiment_orphan_review"
    assert "archive or delete from experiments" in experiment_row.next_safe_step


def test_build_review_plan_orders_highest_priority_first(tmp_path: Path) -> None:
    write(tmp_path / "legacy" / "huge.py", "\n".join("x = 1" for _ in range(1600)))
    write(tmp_path / "legacy" / "orphan.py", "class Old:\n    pass\n")
    write(tmp_path / "experiments" / "orphan_probe.py", "def probe():\n    return None\n")
    write(tmp_path / "forecast" / "big.py", "\n".join("x = 1" for _ in range(900)))
    write(tmp_path / "consumer.py", "import forecast.big\n")

    payload = plan.build_review_plan(
        tmp_path,
        tracked_files=[
            "legacy/huge.py",
            "legacy/orphan.py",
            "experiments/orphan_probe.py",
            "forecast/big.py",
            "consumer.py",
        ],
    )

    assert payload["summary"]["review_rows"] == 4
    assert payload["rows"][0]["path"] == "legacy/huge.py"
    assert payload["rows"][0]["priority"] == 1
    assert any(row["review_type"] == "experiment_orphan_review" for row in payload["rows"])
    assert payload["summary"]["top_priority"] == 1
    assert payload["summary"]["next_action"].startswith("review priority 1 candidate")


def test_exit_code_can_fail_on_review_rows() -> None:
    clean_payload = {"summary": {"review_rows": 0}}
    dirty_payload = {"summary": {"review_rows": 2}}

    assert plan.exit_code_for(dirty_payload, fail_on_review_rows=False) == 0
    assert plan.exit_code_for(clean_payload, fail_on_review_rows=True) == 0
    assert plan.exit_code_for(dirty_payload, fail_on_review_rows=True) == 1


def test_documented_large_module_exception_does_not_create_review_row(tmp_path: Path) -> None:
    write(tmp_path / "config" / "package_module_review_exceptions.json", """{
  "schema_version": 1,
  "exceptions": [
    {
      "path": "trading/big_bot.py",
      "review_state": "accepted_keep",
      "owner": "trading-runtime",
      "reason": "documented keep",
      "evidence": ["tests/test_big_bot.py"]
    }
  ]
}
""")
    write(tmp_path / "trading" / "big_bot.py", "\n".join("x = 1" for _ in range(1700)))
    write(tmp_path / "consumer.py", "import trading.big_bot\n")

    payload = plan.build_review_plan(
        tmp_path,
        tracked_files=[
            "trading/big_bot.py",
            "consumer.py",
            "config/package_module_review_exceptions.json",
        ],
    )

    assert payload["summary"]["review_rows"] == 0
    assert payload["rows"] == []
