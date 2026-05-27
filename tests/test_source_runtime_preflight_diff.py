import unittest
from datetime import datetime, timezone
from unittest.mock import patch


from analysis import project_source_runtime_preflight_diff as diff


class TestSourceRuntimePreflightDiff(unittest.TestCase):
    def test_display_path_renders_repo_relative_paths(self):
        self.assertEqual(
            diff.display_path(diff.PREFLIGHT_MATRIX),
            "reports/analysis/source_preflight_matrix.csv",
        )
        self.assertEqual(
            diff.display_path(diff.RUNTIME_STATE),
            "runtime/polymeteo_minute_state.json",
        )

    def test_hidden_rows_fall_back_to_runtime_state_when_csv_is_empty(self):
        runtime_state = {
            "sources": {
                "metar_avwx": {
                    "status": "failed",
                    "health_state": "down",
                    "current_mode": "down",
                    "publish_eligible": False,
                    "last_success_at": "",
                    "last_error": "aviationweather unavailable",
                },
                "metar_noaa": {
                    "status": "fresh",
                    "health_state": "healthy",
                    "current_mode": "primary",
                    "publish_eligible": True,
                    "last_success_at": "2026-04-30T16:16:12+00:00",
                    "last_error": "",
                },
            }
        }

        rows, used_fallback = diff.hidden_rows_for_report([], runtime_state)

        self.assertTrue(used_fallback)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "metar_avwx")
        self.assertIn("derived from minute-state", rows[0]["operator_visible_warning"])

    def test_render_marks_hidden_rows_as_derived_when_csv_is_empty(self):
        runtime_state = {
            "generated_at": "2026-04-30T16:16:16+00:00",
            "sources": {
                "models": {
                    "status": "stale",
                    "health_state": "degraded",
                    "current_mode": "",
                    "publish_eligible": False,
                    "last_success_at": "2026-04-30T14:37:16+00:00",
                    "last_error": "",
                }
            },
        }

        with patch.object(diff, "read_csv", return_value=[]):
            with patch.object(diff, "read_json", return_value=runtime_state):
                text = diff.render(datetime(2026, 4, 30, 16, 20, tzinfo=timezone.utc))

        self.assertIn("Derived from runtime minute-state", text)
        self.assertIn("`models`", text)
