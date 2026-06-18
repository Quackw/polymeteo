from scripts import runtime_artifact_cleanup_plan as plan
from scripts.audit_runtime_artifacts import ArtifactRow


def test_plan_bucket_keeps_backtest_history_manual() -> None:
    row = ArtifactRow(
        path="data/backtest_snapshots/2026-05-01.jsonl",
        kind="cleanup_candidate",
        size_bytes=100,
        age_days=40.0,
        policy="data/backtest_snapshots",
        action="archive_or_compress",
        note="old",
    )

    bucket, decision, note = plan.plan_bucket_for(row)

    assert bucket == "compress_or_cold_archive"
    assert "cold-archive" in decision
    assert "replay" in note


def test_plan_bucket_rejects_automatic_lock_cleanup() -> None:
    row = ArtifactRow(
        path="runtime/polymeteo.lock",
        kind="cleanup_candidate",
        size_bytes=4,
        age_days=20.0,
        policy="runtime",
        action="review_then_prune",
        note="old",
    )

    bucket, decision, note = plan.plan_bucket_for(row)

    assert bucket == "manual_lock_review"
    assert "process" in decision
    assert "never moved automatically" in note


def test_summary_counts_manual_or_cold_archive_rows() -> None:
    rows = [
        plan.PlanRow(
            path="logs/old.log",
            size_bytes=10,
            age_days=20.0,
            policy="logs",
            action="rotate_or_prune",
            plan_bucket="safe_runtime_archive",
            operator_decision="safe",
            safety_note="safe",
        ),
        plan.PlanRow(
            path="reports/analysis/old.csv",
            size_bytes=90,
            age_days=50.0,
            policy="reports/analysis",
            action="archive_or_prune",
            plan_bucket="generated_report_archive_review",
            operator_decision="manual",
            safety_note="manual",
        ),
    ]

    summary = plan.summarize(rows)

    assert summary["dry_run"] is True
    assert summary["rows"] == 2
    assert summary["candidate_bytes"] == 100
    assert summary["manual_or_cold_archive_rows"] == 1
    assert summary["manual_or_cold_archive_bytes"] == 90
