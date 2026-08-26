import unittest

from legacy.monitor_ltfm import get_best_temp, parse_metar


class WeatherParsingTests(unittest.TestCase):
    def test_parse_metar_reads_precise_temperature(self):
        raw = "LTFM 020850Z 18012KT 9999 SCT020 17/09 Q1015 NOSIG RMK T01720089"
        parsed = parse_metar(raw)
        self.assertEqual(parsed["wind_dir"], "180")
        self.assertEqual(parsed["wind_kt"], 12)
        self.assertAlmostEqual(parsed["temp_c_precise"], 17.2)

    def test_get_best_temp_prefers_precise_value(self):
        raw = "LTFM 020850Z 18012KT 9999 SCT020 17/09 Q1015 NOSIG RMK T01720089"
        parsed = parse_metar(raw)
        best_temp, is_precise = get_best_temp(parsed)
        self.assertTrue(is_precise)
        self.assertAlmostEqual(best_temp, 17.2)


if __name__ == "__main__":
    unittest.main()
