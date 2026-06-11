from __future__ import annotations

from scripts import reports_analysis_script_consumer_review as review


def test_row_for_consumer_marks_runner_managed_as_high_risk() -> None:
    row = review.row_for_consumer(
        source_path="old_report.md",
        consumer_path="scripts/runner_stage.py",
        script_lookup={
            "scripts/runner_stage.py": {
                "coverage": "runner_managed",
                "status": "active_runner_stage",
                "owner": "runner",
                "safe_to_run": "yes, via runner",
                "cron_systemd": "yes",
            }
        },
    )

    assert row.recommended_action == "keep_until_runner_consumer_migrated"
    assert row.migration_risk == "high"
    assert row.catalog_coverage == "runner_managed"


def test_row_for_consumer_marks_analysis_module_review() -> None:
    row = review.row_for_consumer(
        source_path="network_matrix.csv",
        consumer_path="analysis/project_network.py",
        script_lookup={},
    )

    assert row.consumer_kind == "analysis_module"
    assert row.catalog_coverage == "analysis_module"
    assert row.recommended_action == "review_analysis_module_reference"
    assert row.migration_risk == "medium"


def test_row_for_consumer_marks_pattern_script_candidate() -> None:
    row = review.row_for_consumer(
        source_path="london_report.md",
        consumer_path="scripts/build_london_report.py",
        script_lookup={
            "scripts/build_london_report.py": {
                "coverage": "pattern_catalog",
                "status": "pattern_build_or_refresh_tool",
                "owner": "pattern",
                "safe_to_run": "case-by-case",
                "cron_systemd": "unknown",
            }
        },
    )

    assert row.recommended_action == "candidate_pattern_consumer_migration"
    assert row.migration_risk == "medium"


def test_row_for_consumer_marks_direct_research_script_low_risk_candidate() -> None:
    row = review.row_for_consumer(
        source_path="polymeteo_report.csv",
        consumer_path="scripts/report.py",
        script_lookup={
            "scripts/report.py": {
                "coverage": "direct_catalog",
                "status": "analysis_report",
                "owner": "research",
                "safe_to_run": "yes",
                "cron_systemd": "no",
            }
        },
    )

    assert row.recommended_action == "candidate_direct_catalog_consumer_migration"
    assert row.migration_risk == "low"


def test_exit_code_can_fail_on_runner_edges() -> None:
    clean_payload = {"summary": {"runner_or_systemd_edges": 0}}
    dirty_payload = {"summary": {"runner_or_systemd_edges": 1}}

    assert review.exit_code_for(dirty_payload, fail_on_runner_edges=False) == 0
    assert review.exit_code_for(clean_payload, fail_on_runner_edges=True) == 0
    assert review.exit_code_for(dirty_payload, fail_on_runner_edges=True) == 1


def test_build_consumer_summaries_rolls_up_edges_by_consumer() -> None:
    script_lookup = {
        "scripts/build_city.py": {
            "coverage": "pattern_catalog",
            "status": "pattern_build_or_refresh_tool",
            "owner": "pattern",
            "safe_to_run": "case-by-case",
            "cron_systemd": "unknown",
        }
    }
    rows = [
        review.row_for_consumer(
            source_path="london_hourly_archive.csv",
            consumer_path="scripts/build_city.py",
            script_lookup=script_lookup,
        ),
        review.row_for_consumer(
            source_path="london_settlement_crosscheck.csv",
            consumer_path="scripts/build_city.py",
            script_lookup=script_lookup,
        ),
    ]

    summaries = review.build_consumer_summaries(rows)

    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.consumer_path == "scripts/build_city.py"
    assert summary.edge_count == 2
    assert summary.report_count == 2
    assert summary.families == "london"
    assert summary.highest_migration_risk == "medium"
    assert summary.recommended_action == "migrate_pattern_consumer_paths"
