import unittest

from scripts.polymeteo_source_reliability_diagnostics import compute_city_summary, compute_source_coverage


class SourceReliabilityDiagnosticsTests(unittest.TestCase):
    def test_compute_city_summary_marks_bootstrap_status_without_verification_rows(self):
        snapshot_rows = [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "metar_age_min": 12,
                "model_range": 1.8,
                "consensusstatus": "mixed",
                "nowcaststatus": "high",
            }
            for _ in range(160)
        ]
        station_day_rows = [
            {"icao": "ZSPD", "city": "Shanghai", "error": -0.5, "contract_hit": True}
            for _ in range(4)
        ]

        rows = compute_city_summary(snapshot_rows, station_day_rows, [])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["evidence_status"], "bootstrap_usable")
        self.assertEqual(row["verification_rows"], 0)
        self.assertAlmostEqual(row["stale_metar_rate"], 0.0)
        self.assertAlmostEqual(row["mixed_consensus_rate"], 1.0)
        self.assertAlmostEqual(row["nowcast_alert_rate"], 1.0)
        self.assertIn("bootstrap", row["quality_note"])

    def test_compute_source_coverage_reports_waiting_verification_for_taf_wu_pws(self):
        snapshot_rows = [
            {"metar_temp": 10.0, "model_avg": 12.0, "consensusstatus": "ok", "nowcaststatus": "low", "daystate": "morning_build"},
            {"metar_temp": 11.0, "model_avg": 13.0, "consensusstatus": "", "nowcaststatus": "", "daystate": ""},
        ]
        rows = compute_source_coverage(snapshot_rows, [])
        lookup = {row["source"]: row for row in rows}
        self.assertEqual(lookup["METAR"]["status"], "bootstrapped")
        self.assertEqual(lookup["TAF"]["status"], "waiting_for_verification")
        self.assertEqual(lookup["WU"]["status"], "waiting_for_verification")
        self.assertEqual(lookup["PWS"]["status"], "waiting_for_verification")


if __name__ == "__main__":
    unittest.main()
