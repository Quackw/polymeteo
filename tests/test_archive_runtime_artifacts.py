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

    def test_safe_candidate_rejects_runtime_gate_sentinels(self) -> None:
        for path in ["runtime/telegram_outbound_disabled", "runtime/alerts_disabled"]:
            with self.subTest(path=path):
                row = ArtifactRow(
                    path=path,
                    kind="cleanup_candidate",
                    size_bytes=0,
                    age_days=99.0,
                    policy="runtime",
                    action="review_then_prune",
                    note="old",
                )
                self.assertFalse(archive.is_safe_candidate(row))

    def test_build_summary_is_machine_readable(self) -> None:
        batch_dir = archive.ARCHIVE_ROOT / "20260610T000000Z"
        manifest = batch_dir / "dry_run_manifest.jsonl"
        summary = archive.build_summary(
            mode="dry-run",
            entries=[{"path": "runtime/old.log"}],
            candidate_bytes=2048,
            manifest=manifest,
            batch_dir=batch_dir,
        )

        self.assertTrue(summary["dry_run"])
        self.assertEqual(1, summary["entries"])
        self.assertEqual(2048, summary["candidate_bytes"])
        self.assertEqual("2.0 KB", summary["candidate_size"])
        self.assertEqual(sorted(archive.SAFE_POLICIES), summary["safe_policies"])
        self.assertEqual("archive/runtime_artifacts/20260610T000000Z/dry_run_manifest.jsonl", summary["manifest"])
