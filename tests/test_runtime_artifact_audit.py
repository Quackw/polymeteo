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
        self.assertIn("data/backtest_snapshots", directories)
        self.assertIn("external/poly-market-backtesting", directories)

    def test_report_paths_are_under_analysis_reports(self) -> None:
        self.assertEqual(audit.REPORT_MD.name, "runtime_artifact_audit.md")
        self.assertEqual(audit.REPORT_CSV.name, "runtime_artifact_audit.csv")
        self.assertEqual(Path("reports/analysis"), audit.REPORT_MD.relative_to(audit.ROOT).parent)
