import tempfile
import unittest
from pathlib import Path

from analysis.project_source_health import build_source_health_rows, render_source_health_markdown, write_source_health_reports


class SourceHealthTests(unittest.TestCase):
    def test_build_source_health_rows_includes_mode_and_last_error(self):
        snapshot = {
            "sources": {
                "metar_pipeline": {
                    "status": "fresh",
                    "current_mode": "noaa_primary",
                    "last_success_at": "2026-04-21T07:00:00+00:00",
                    "last_error": None,
                    "last_detail": "UUWW:metar_noaa_primary",
                },
                "metar_checkwx": {
                    "status": "failed",
                    "current_mode": "down",
                    "last_success_at": None,
                    "last_error": "checkwx unavailable",
                    "last_detail": "UUWW:checkwx_unavailable",
                },
            }
        }

        rows = build_source_health_rows(snapshot, source_order=["metar_pipeline", "metar_checkwx"])

        self.assertEqual(rows[0]["source"], "metar_pipeline")
        self.assertEqual(rows[0]["health"], "healthy")
        self.assertEqual(rows[0]["current_mode"], "noaa_primary")
        self.assertEqual(rows[1]["health"], "down")
        self.assertEqual(rows[1]["last_error"], "checkwx unavailable")

    def test_write_source_health_reports_writes_markdown_and_csv(self):
        snapshot = {
            "sources": {
                "metar_pipeline": {
                    "status": "partial",
                    "current_mode": "cached_last_good",
                    "last_success_at": "2026-04-21T07:10:00+00:00",
                    "last_error": None,
                    "last_detail": "EHAM:cached_last_good",
                }
            }
        }
        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "source_health_table.md"
            csv_path = Path(td) / "source_health_table.csv"
            rows = write_source_health_reports(snapshot, md_path, csv_path)

            self.assertEqual(len(rows), 12)
            self.assertTrue(md_path.exists())
            self.assertTrue(csv_path.exists())
            self.assertIn("cached_last_good", render_source_health_markdown(rows))


if __name__ == "__main__":
    unittest.main()
