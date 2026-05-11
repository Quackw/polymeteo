import unittest

from scripts.polymeteo_source_action_plan import build_action_rows


class SourceActionPlanTests(unittest.TestCase):
    def test_build_action_rows_covers_required_cities(self):
        summary_rows = [
            {
                "icao": icao,
                "city": icao,
                "evidence_status": "bootstrap_usable",
                "station_day_rows": 4,
                "verification_rows": 0,
                "stale_metar_rate": 0.05,
                "model_spread_avg": 1.5,
                "mixed_consensus_rate": 0.1,
                "nowcast_alert_rate": 0.2,
                "tmax_mae": 0.3,
                "quality_note": "bootstrap note",
            }
            for icao in ["RJTT", "ZSPD", "UUWW", "EFHK", "EDDM", "LTFM", "EGLC", "LTAC", "LEMD", "LFPB", "EHAM", "EPWA", "LLBG"]
        ]
        rows = build_action_rows(summary_rows)
        self.assertEqual(len(rows), 13)
        lookup = {row["icao"]: row for row in rows}
        self.assertEqual(lookup["RJTT"]["weak_source"], "models")
        self.assertEqual(lookup["LLBG"]["weak_source"], "PWS/nearby")
        self.assertEqual(lookup["EFHK"]["severity"], "P0")
        self.assertEqual(lookup["LEMD"]["severity"], "P1")


if __name__ == "__main__":
    unittest.main()
