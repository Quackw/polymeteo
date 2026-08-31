import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.weather_core_bias_corrections import (
    build_bias_corrections,
    lookup_correction,
    run_weather_core_bias_corrections,
)


def sample_row(icao="ZSPD", forecast=30.0, truth=28.0, day_state="NEAR_PEAK", time_segment="afternoon"):
    return {
        "icao": icao,
        "season": "spring",
        "day_state": day_state,
        "time_segment": time_segment,
        "forecast_max_c": forecast,
        "forecast_error_c": round(forecast - truth, 2),
        "truth_max_c": truth,
        "truth_bucket": truth,
        "exact_bucket_hit": int(round(forecast) == round(truth)),
        "truth_divergence_status": "aligned",
    }


class WeatherCoreBiasCorrectionsTests(unittest.TestCase):
    def test_build_city_bias_correction_reduces_warm_bias(self):
        rows = [sample_row() for _ in range(80)]

        payload = build_bias_corrections(rows)
        city = payload["cities"]["ZSPD"]

        self.assertLess(city["correction_c"], 0)
        self.assertAlmostEqual(city["bias_c"], 2.0)
        self.assertIn("city:ZSPD", payload["corrections"])
        self.assertLess(payload["overall_score"]["corrected_mae_c"], payload["overall_score"]["raw_mae_c"])

    def test_lookup_uses_segment_before_city_fallback(self):
        rows = [sample_row(day_state="NEAR_PEAK") for _ in range(80)]
        rows.extend(sample_row(day_state="PAST_PEAK", forecast=26.0, truth=27.0) for _ in range(35))

        payload = build_bias_corrections(rows)
        correction = lookup_correction(sample_row(day_state="PAST_PEAK", forecast=26.0, truth=27.0), payload["corrections"])

        self.assertEqual(correction["scope"], "city_season_day_time")
        self.assertGreater(correction["correction_c"], 0)

    def test_run_writes_artifact_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            input_path = tmp / "weather_core_feature_log.jsonl"
            input_path.write_text(
                "\n".join(json.dumps(sample_row()) for _ in range(80)) + "\n",
                encoding="utf-8",
            )
            output_path = tmp / "bias.json"
            report_path = tmp / "bias.md"

            result = run_weather_core_bias_corrections(
                input_path=input_path,
                output_path=output_path,
                report_path=report_path,
            )
            artifact = json.loads(output_path.read_text(encoding="utf-8"))
            report = report_path.read_text(encoding="utf-8")

        self.assertEqual(result["city_count"], 1)
        self.assertIn("ZSPD", artifact["cities"])
        self.assertIn("Weather Core Bias Corrections", report)

    def test_night_runner_bias_corrections_is_fail_open(self):
        with patch(
            "scripts.weather_core_bias_corrections.run_weather_core_bias_corrections",
            return_value={"training_row_count": 10, "city_count": 2, "correction_count": 3},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_weather_core_bias_corrections_maintenance())

        with patch(
            "scripts.weather_core_bias_corrections.run_weather_core_bias_corrections",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_weather_core_bias_corrections_maintenance())


if __name__ == "__main__":
    unittest.main()
