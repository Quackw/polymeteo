import unittest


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
