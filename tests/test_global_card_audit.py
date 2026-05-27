import unittest
from unittest.mock import patch

from scripts.build_global_card_audit import _build_supported_city_snapshots


class GlobalCardAuditTests(unittest.TestCase):
    def test_supported_snapshots_accept_lfpb_paris_example(self):
        paris_lfpb_only = [
            {"icao": "LLBG", "city_name": "Tel Aviv"},
            {"icao": "UUWW", "city_name": "Moscow"},
            {"icao": "LFPB", "city_name": "Paris"},
            {"icao": "EFHK", "city_name": "Helsinki"},
            {"icao": "LTFM", "city_name": "Istanbul"},
        ]

        with patch(
            "scripts.build_global_card_audit.get_example_weather_card_snapshots",
            return_value=paris_lfpb_only,
        ):
            rows = _build_supported_city_snapshots()

        self.assertTrue(any(row["icao"] == "LFPB" for row in rows))


if __name__ == "__main__":
    unittest.main()
