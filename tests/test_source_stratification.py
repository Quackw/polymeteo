import unittest

from analysis.project_source_stratification import (
    build_city_regime_reliability,
    build_source_regime_reliability,
    build_verification_completeness_rows,
    build_verification_grade_distribution,
)


class SourceStratificationTests(unittest.TestCase):
    def _rows(self):
        return [
            {
                "icao": "RJTT",
                "verification_quality_grade": "B",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.4,
                "peak_timing_error": None,
                "metar_age_at_issue": 20,
                "model_spread_at_issue": 2.4,
                "taf_support_flag": None,
                "taf_present_at_issue": None,
                "wu_supported_flag": None,
                "pws_supported_flag": None,
                "nearby_supported_flag": True,
                "nearby_count_at_issue": 3,
                "realized_rain_flag": False,
                "realized_ts_flag": False,
                "closeout_mode_at_issue": True,
                "confidence_at_issue": 55,
                "source_qc_snapshot": {
                    "stale_flags": [],
                    "source_conflict_flags": ["forecast_above_daymax_after_peak"],
                    "parse_flags": [],
                },
            },
            {
                "icao": "ZSPD",
                "verification_quality_grade": "D",
                "issued_phase": "before_peak",
                "tmax_absolute_error": 1.2,
                "peak_timing_error": None,
                "metar_age_at_issue": 40,
                "model_spread_at_issue": 1.1,
                "taf_support_flag": None,
                "taf_present_at_issue": None,
                "wu_supported_flag": None,
                "pws_supported_flag": None,
                "nearby_supported_flag": None,
                "nearby_count_at_issue": None,
                "realized_rain_flag": True,
                "realized_ts_flag": False,
                "closeout_mode_at_issue": False,
                "confidence_at_issue": 78,
                "source_qc_snapshot": {
                    "stale_flags": ["stale_metar"],
                    "source_conflict_flags": [],
                    "parse_flags": [],
                },
            },
        ]

    def test_completeness_and_grade_distribution(self):
        completeness = build_verification_completeness_rows(self._rows())
        grades = build_verification_grade_distribution(self._rows())
        self.assertEqual(len(completeness), 6)
        self.assertEqual(sum(row["row_count"] for row in grades), 2)

    def test_source_and_city_regime_outputs_are_sample_aware(self):
        source_rows = build_source_regime_reliability(self._rows())
        city_rows = build_city_regime_reliability(self._rows())
        self.assertTrue(source_rows)
        self.assertTrue(city_rows)
        self.assertTrue(all("weak_sample_flag" in row for row in source_rows))
        self.assertTrue(all("sample_size" in row for row in city_rows))


if __name__ == "__main__":
    unittest.main()
