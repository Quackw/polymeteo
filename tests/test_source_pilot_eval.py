import unittest

from analysis.project_source_candidates import SOURCE_CANDIDATES
from analysis.project_source_pilot_eval import build_source_pilot_rows


class SourcePilotEvalTests(unittest.TestCase):
    def test_build_source_pilot_rows_preserves_recommendation_fields(self):
        rows = build_source_pilot_rows(SOURCE_CANDIDATES)
        self.assertGreaterEqual(len(rows), 6)
        first = rows[0]
        self.assertIn("pilot_recommendation", first)
        self.assertIn("free_freemium_paid", first)
        self.assertIn("terms_licensing_risk", first)


if __name__ == "__main__":
    unittest.main()
