from pathlib import Path
import unittest

from project_paths import BASE_DIR
from analysis.weather_market_backtest import DEFAULT_CITY_DAY_OUTPUT_PATH, DEFAULT_DB_PATH, DEFAULT_OUTPUT_PATH
from analysis.weather_market_model_join import (
    DEFAULT_FORECAST_HISTORY_PATH,
    DEFAULT_MARKET_PATH,
    DEFAULT_OUTPUT_PATH as JOIN_OUTPUT_PATH,
    DEFAULT_REPORT_PATH as JOIN_REPORT_PATH,
)
from analysis.weather_market_research import (
    DEFAULT_INPUT_PATH,
    DEFAULT_OUTPUT_PATH as RESEARCH_OUTPUT_PATH,
    DEFAULT_REPORT_PATH as RESEARCH_REPORT_PATH,
)
from scripts import local_project_structure_audit as structure_audit


LEGACY_PATH = "/Users/mac/Documents/Погода"


class LocalProjectStructureTests(unittest.TestCase):
    def test_market_script_defaults_are_project_relative(self):
        paths = [
            DEFAULT_DB_PATH,
            DEFAULT_OUTPUT_PATH,
            DEFAULT_CITY_DAY_OUTPUT_PATH,
            DEFAULT_INPUT_PATH,
            RESEARCH_OUTPUT_PATH,
            RESEARCH_REPORT_PATH,
            DEFAULT_MARKET_PATH,
            DEFAULT_FORECAST_HISTORY_PATH,
            JOIN_OUTPUT_PATH,
            JOIN_REPORT_PATH,
        ]

        for path in paths:
            self.assertTrue(path.is_absolute())
            self.assertTrue(path.is_relative_to(BASE_DIR), path)

    def test_working_market_scripts_do_not_hardcode_legacy_documents_path(self):
        files = [
            BASE_DIR / "analysis" / "weather_market_backtest.py",
            BASE_DIR / "analysis" / "weather_market_research.py",
            BASE_DIR / "analysis" / "weather_market_model_join.py",
        ]

        for path in files:
            self.assertNotIn(LEGACY_PATH, path.read_text(encoding="utf-8"))

    def test_local_structure_audit_script_exists(self):
        audit_script = BASE_DIR / "scripts/local_project_structure_audit.py"
        self.assertTrue(audit_script.exists())
        self.assertTrue(audit_script.read_text(encoding="utf-8").startswith("#!/usr/bin/env python3"))

    def test_local_structure_docs_exist(self):
        docs = [
            BASE_DIR / "docs/LOCAL_PROJECT_STRUCTURE.md",
            BASE_DIR / "docs/LOCAL_PROJECT_STRUCTURE_TZ.md",
        ]
        for path in docs:
            self.assertTrue(path.exists())
            text = path.read_text(encoding="utf-8")
            self.assertIn("canonical", text.lower())

    def test_local_structure_summary_is_machine_readable(self):
        rows = [
            structure_audit.FileComparison("old.py", "only_legacy", None, 10),
            structure_audit.FileComparison("new.py", "only_canonical", 20, None),
            structure_audit.FileComparison("changed.py", "different", 30, 40),
        ]
        refs = [
            ("project_runtime_path.py", 10, "LEGACY"),
            ("docs/example.md", 2, "LEGACY"),
        ]

        summary = structure_audit.build_summary(None, rows, refs, generated_at_utc="2026-06-10T00:00:00+00:00")

        self.assertEqual(1, summary["runtime_code_legacy_refs"])
        self.assertEqual(1, summary["doc_template_metadata_legacy_refs"])
        self.assertEqual(
            {"different": 1, "only_legacy": 1, "only_canonical": 1, "same": 0},
            summary["comparison_counts"],
        )
        self.assertIn("fix executable", summary["next_action"])

    def test_local_structure_exit_code_can_fail_on_action_needed(self):
        ok_summary = {
            "legacy_alias_points_to_canonical": True,
            "runtime_code_legacy_refs": 0,
        }
        broken_alias = {
            "legacy_alias_points_to_canonical": False,
            "runtime_code_legacy_refs": 0,
        }
        broken_refs = {
            "legacy_alias_points_to_canonical": True,
            "runtime_code_legacy_refs": 1,
        }

        self.assertEqual(0, structure_audit.exit_code_for(broken_alias, fail_on_action_needed=False))
        self.assertEqual(0, structure_audit.exit_code_for(ok_summary, fail_on_action_needed=True))
        self.assertEqual(1, structure_audit.exit_code_for(broken_alias, fail_on_action_needed=True))
        self.assertEqual(1, structure_audit.exit_code_for(broken_refs, fail_on_action_needed=True))


if __name__ == "__main__":
    unittest.main()
