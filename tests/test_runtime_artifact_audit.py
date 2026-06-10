from pathlib import Path
from unittest import TestCase

from scripts import audit_runtime_artifacts as audit


class RuntimeArtifactAuditTests(TestCase):
    def test_human_size_formats_units(self) -> None:
        self.assertEqual(audit.human_size(42), "42 B")
        self.assertEqual(audit.human_size(2048), "2.0 KB")
        self.assertEqual(audit.human_size(5 * 1024 * 1024), "5.0 MB")

    def test_build_rows_includes_directory_watchlist(self) -> None:
        rows = audit.build_rows(top_n=1)
        directories = {row.path for row in rows if row.kind == "directory"}
        paths = {row.path for row in rows}
        self.assertIn("data/backtest_snapshots", directories)
        self.assertIn("external/poly-market-backtesting", paths)

    def test_report_paths_are_under_analysis_reports(self) -> None:
        self.assertEqual(audit.REPORT_MD.name, "runtime_artifact_audit.md")
        self.assertEqual(audit.REPORT_CSV.name, "runtime_artifact_audit.csv")
        self.assertEqual(audit.REPORT_JSON.name, "runtime_artifact_audit.json")
        self.assertEqual(Path("reports/analysis"), audit.REPORT_MD.relative_to(audit.ROOT).parent)

    def test_build_summary_is_machine_readable_dry_run(self) -> None:
        rows = [
            audit.ArtifactRow("logs", "directory", 100, None, "logs", "rotate_or_prune", "logs"),
            audit.ArtifactRow("logs/old.log", "cleanup_candidate", 40, 30.0, "logs", "rotate_or_prune", "old"),
            audit.ArtifactRow("runtime", "missing", 0, None, "runtime", "none", "missing"),
        ]

        summary = audit.build_summary(rows, generated_at_utc="2026-06-10T00:00:00+00:00")

        self.assertTrue(summary["dry_run"])
        self.assertEqual(1, summary["directory_watchlist_rows"])
        self.assertEqual(1, summary["cleanup_candidates"])
        self.assertEqual(40, summary["candidate_bytes"])
        self.assertEqual(["runtime"], summary["missing_policy_paths"])
        self.assertIn("rotate_or_prune", summary["by_action"])
