from datetime import date
from unittest import TestCase

from scripts.refresh_hong_kong_hko_history import (
    build_hko_hka_comparison,
    parse_daily_extract_payload,
    parse_opendata_clmmaxt_csv,
    summarize_comparison,
)


class HongKongHKOHistoryTests(TestCase):
    def test_daily_extract_parser_uses_absolute_daily_max_column(self):
        payload = {
            "stn": {
                "data": [
                    {
                        "month": 5,
                        "dayData": [
                            ["12", "1008.6", "31.6", "27.6", "25.0"],
                            ["Mean/Total", "1012.7", "27.6", "24.7", "23.0"],
                        ],
                    }
                ]
            }
        }

        rows = parse_daily_extract_payload(payload, year=2026, month=5, source_url="https://example.test")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["local_date"], "2026-05-12")
        self.assertEqual(rows[0]["daily_max_c"], "31.6")
        self.assertEqual(rows[0]["settlement_bucket"], 31)

    def test_hko_hka_comparison_flags_airport_bucket_divergence(self):
        hko = [{"local_date": "2026-03-01", "daily_max_c": "21.1"}]
        hka = [{"local_date": "2026-03-01", "daily_max_c": "27.2"}]

        rows = build_hko_hka_comparison(hko, hka)
        summary = summarize_comparison(rows)

        self.assertEqual(rows[0]["bucket_match"], "false")
        self.assertEqual(rows[0]["settlement_alignment_risk"], "AIRPORT_BUCKET_DIVERGES")
        self.assertEqual(summary["status"], "AIRPORT_NOT_SETTLEMENT_SAFE")

    def test_opendata_parser_accepts_hka_csv_rows(self):
        text = "Daily Maximum Temperature\nYear,Month,Day,Value,data Completeness\n2026,1,18,25.7,C\n"

        rows = parse_opendata_clmmaxt_csv(text, station="HKA", source_url="https://example.test")

        self.assertEqual(rows[0]["station"], "HKA")
        self.assertEqual(rows[0]["local_date"], date(2026, 1, 18).isoformat())
        self.assertEqual(rows[0]["daily_max_c"], "25.7")
