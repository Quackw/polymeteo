import unittest

from analysis.project_settlement_passports import (
    build_settlement_passport_rows,
    classify_passport_readiness,
    settlement_station_from_config,
)


class SettlementPassportTests(unittest.TestCase):
    def test_wu_station_uses_wu_location_as_settlement_station(self):
        cfg = {
            "name": "London",
            "source": "Weather Underground (EGLC)",
            "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
            "wu_location": "EGLC:9:GB",
        }

        station = settlement_station_from_config("EGLC", cfg)

        self.assertEqual(station["resolution_mode"], "wu_daily_history_finalized")
        self.assertEqual(station["settlement_station"], "EGLC")
        self.assertIn("finalized daily history", station["station_rule"])

    def test_direct_station_is_confirmed_when_runtime_truth_passes(self):
        cfg = {"name": "Tel Aviv", "source": "NOAA / weather.gov"}
        signals = {
            "LLBG": {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "temperature_truth_contract_status": "market_confirmed",
                "settlement_truth_check": "pass",
                "settlement_verification_state": "verified_direct",
                "settlement_mismatch_detected": False,
            }
        }

        rows = build_settlement_passport_rows({"LLBG": cfg}, signals=signals)

        self.assertEqual(rows[0]["passport_status"], "CONFIRMED")
        self.assertEqual(rows[0]["settlement_station"], "LLBG")

    def test_mismatch_blocks_even_if_city_has_source(self):
        status, blocker = classify_passport_readiness(
            contract_status="blocked_by_source_mismatch",
            settlement_check="fail",
            verification_state="mismatch_detected",
            verification_label="needs verification",
            mismatch=True,
            resolution_mode="wu_daily_history_finalized",
        )

        self.assertEqual(status, "BLOCKED")
        self.assertIn("mismatch", blocker)

    def test_open_day_wu_source_stays_watch_not_confirmed(self):
        status, blocker = classify_passport_readiness(
            contract_status="pending_confirmation",
            settlement_check="watch",
            verification_state="verified_open_day",
            verification_label="support-only",
            mismatch=False,
            resolution_mode="wu_daily_history_finalized",
        )

        self.assertEqual(status, "WATCH")
        self.assertIn("open-day", blocker)

    def test_wu_open_day_profile_downgrades_runtime_confirmed_to_watch(self):
        cfg = {
            "name": "Shanghai",
            "source_url": "https://www.wunderground.com/history/daily/cn/shanghai/ZSPD",
            "wu_location": "ZSPD:9:CN",
        }
        signals = {
            "ZSPD": {
                "icao": "ZSPD",
                "city": "Shanghai",
                "temperature_truth_contract_status": "market_confirmed",
                "settlement_truth_check": "pass",
                "settlement_verification_state": "verified_direct",
                "settlement_mismatch_detected": False,
            }
        }
        profiles = {
            "ZSPD": {
                "settlement_profile": "open-day support city",
            }
        }

        rows = build_settlement_passport_rows({"ZSPD": cfg}, signals=signals, profiles=profiles)

        self.assertEqual(rows[0]["passport_status"], "WATCH")
        self.assertIn("open-day support", rows[0]["blocker"])


if __name__ == "__main__":
    unittest.main()
