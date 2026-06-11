from __future__ import annotations

from scripts import reports_analysis_consumer_reference_review as review


def test_plan_row_classifies_active_references_as_keep_until_migrated() -> None:
    row = review.plan_row(
        {
            "source_path": "active_report.md",
            "retention_class": "90d",
            "age_days": 60,
            "size_bytes": 123,
            "consumer_reference_count": 2,
            "consumer_reference_samples": "forecast/model.py, scripts/consumer.py",
        }
    )

    assert row is not None
    assert row.reference_class == "active_code_reference"
    assert row.recommended_action == "keep_until_active_consumer_migrated"
    assert row.active_reference_count == 1
    assert row.script_reference_count == 1
    assert row.active_reference_samples == "forecast/model.py"


def test_plan_row_classifies_scripts_without_active_packages() -> None:
    row = review.plan_row(
        {
            "source_path": "script_report.md",
            "consumer_reference_count": 2,
            "consumer_reference_samples": "scripts/build_report.py, analysis/project_report.py",
        }
    )

    assert row is not None
    assert row.reference_class == "script_or_analysis_reference"
    assert row.recommended_action == "review_script_consumer_before_archive"
    assert row.script_reference_count == 2


def test_plan_row_surfaces_docs_tests_only_candidates() -> None:
    row = review.plan_row(
        {
            "source_path": "doc_report.md",
            "consumer_reference_count": 2,
            "consumer_reference_samples": "docs/runbook.md, tests/test_report.py",
        }
    )

    assert row is not None
    assert row.reference_class == "docs_tests_only_reference"
    assert row.recommended_action == "candidate_after_doc_test_review"
    assert row.doc_test_reference_count == 2


def test_plan_row_surfaces_legacy_experiment_only_candidates() -> None:
    row = review.plan_row(
        {
            "source_path": "legacy_report.md",
            "consumer_reference_count": 2,
            "consumer_reference_samples": "legacy/old.py, experiments/probe.py",
        }
    )

    assert row is not None
    assert row.reference_class == "legacy_experiment_only_reference"
    assert row.recommended_action == "candidate_after_legacy_review"
    assert row.legacy_experiment_reference_count == 2


def test_plan_row_ignores_unreferenced_rows() -> None:
    assert review.plan_row({"source_path": "unref.md", "consumer_reference_count": 0}) is None


def test_exit_code_can_fail_on_active_or_script_refs() -> None:
    clean_payload = {
        "summary": {
            "active_code_reference_rows": 0,
            "script_or_analysis_reference_rows": 0,
        }
    }
    dirty_payload = {
        "summary": {
            "active_code_reference_rows": 1,
            "script_or_analysis_reference_rows": 0,
        }
    }
    script_payload = {
        "summary": {
            "active_code_reference_rows": 0,
            "script_or_analysis_reference_rows": 1,
        }
    }

    assert review.exit_code_for(dirty_payload, fail_on_active_refs=False) == 0
    assert review.exit_code_for(clean_payload, fail_on_active_refs=True) == 0
    assert review.exit_code_for(dirty_payload, fail_on_active_refs=True) == 1
    assert review.exit_code_for(script_payload, fail_on_active_refs=True) == 1
