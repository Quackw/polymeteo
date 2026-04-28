import unittest

from scripts.polymeteo_source_live_pipeline_debug import (
    build_controlled_reproduction_rows,
    build_path_matrix,
    classify_row_origin,
)


class SourceLivePipelineDebugTests(unittest.TestCase):
    def test_classify_row_origin_uses_row_id_prefix(self):
        self.assertEqual(classify_row_origin("backfill:2026-04-20:ZSPD:x"), "backfill")
        self.assertEqual(classify_row_origin("live:2026-04-20:RJTT"), "live")
        self.assertEqual(classify_row_origin("2026-04-20:RJTT:issue"), "live")
        self.assertEqual(classify_row_origin(""), "unknown")

    def test_path_matrix_covers_runtime_writer_and_monitor(self):
        rows = build_path_matrix()
        stages = {row.stage_name for row in rows}
        self.assertIn("Runtime close boundary", stages)
        self.assertIn("Nightly trigger", stages)
        self.assertIn("Monitor/report aggregation", stages)

    def test_controlled_reproductions_include_historical_and_post_fix_cases(self):
        rows = build_controlled_reproduction_rows()
        case_ids = {row["case_id"] for row in rows}
        self.assertIn("P0-RJTT-historical", case_ids)
        self.assertIn("Simple-EHAM-controlled", case_ids)
        self.assertIn("P0-ZSPD-post-fix-waiting", case_ids)


if __name__ == "__main__":
    unittest.main()
