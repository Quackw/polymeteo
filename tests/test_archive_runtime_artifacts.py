from unittest import TestCase

from scripts import archive_runtime_artifacts as archive
from scripts.audit_runtime_artifacts import ArtifactRow


class ArchiveRuntimeArtifactsTests(TestCase):
    def test_safe_candidate_allows_only_disposable_policies(self) -> None:
        row = ArtifactRow(
            path="runtime/old.log",
            kind="cleanup_candidate",
            size_bytes=10,
            age_days=10.0,
            policy="runtime",
            action="review_then_prune",
            note="old",
        )
        self.assertTrue(archive.is_safe_candidate(row))

    def test_safe_candidate_rejects_backtest_history(self) -> None:
        row = ArtifactRow(
            path="data/backtest_snapshots/2026-04-01.jsonl",
            kind="cleanup_candidate",
            size_bytes=10,
            age_days=40.0,
            policy="data/backtest_snapshots",
            action="archive_or_compress",
            note="old",
        )
        self.assertFalse(archive.is_safe_candidate(row))

    def test_safe_candidate_rejects_lock_files(self) -> None:
        row = ArtifactRow(
            path="runtime/live.lock",
            kind="cleanup_candidate",
            size_bytes=1,
            age_days=99.0,
            policy="runtime",
            action="review_then_prune",
            note="old",
        )
        self.assertFalse(archive.is_safe_candidate(row))
