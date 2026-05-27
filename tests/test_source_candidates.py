import unittest

from evidence.project_source_candidates import SOURCE_CANDIDATES


class SourceCandidatesTests(unittest.TestCase):
    def test_candidates_have_recommendations_and_priorities(self):
        self.assertGreaterEqual(len(SOURCE_CANDIDATES), 6)
        names = {row["source_name"] for row in SOURCE_CANDIDATES}
        self.assertIn("SPECI / METAR AUTO / higher-frequency airport obs", names)
        self.assertIn("Radar / precipitation nowcast", names)
        for row in SOURCE_CANDIDATES:
            self.assertIn(row["recommendation"], {"adopt now", "pilot", "later", "reject"})
            self.assertIn(row["priority"], {"P0", "P1", "P2"})
            self.assertIn(row["pilot_recommendation"], {"run pilot", "defer", "reject"})
            self.assertIn("free_freemium_paid", row)
            self.assertIn("terms_licensing_risk", row)


if __name__ == "__main__":
    unittest.main()
