from unittest import TestCase

from scripts.build_seattle_readiness import build_nearby_rows, summarize_shadow_journal, summarize_wu_web_probe


class SeattleReadinessTests(TestCase):
    def test_nearby_rows_keep_ksea_as_primary(self):
        rows = build_nearby_rows()
        by_icao = {row["icao"]: row for row in rows}

        self.assertEqual(by_icao["KSEA"]["status"], "PRIMARY_SETTLEMENT_SOURCE")
        self.assertEqual(by_icao["KBFI"]["status"], "SUPPORT_ONLY")
        self.assertEqual(by_icao["KRNT"]["status"], "SUPPORT_ONLY")
        self.assertGreater(by_icao["KPAE"]["distance_km"], 40)

    def test_wu_web_probe_aligned_when_market_matches_wu(self):
        summary = summarize_wu_web_probe(
            [
                {
                    "market_matches_wu_web_v1": "true",
                    "market_matches_iem_ksea": "true",
                    "wu_web_matches_iem": "true",
                }
                for _ in range(30)
            ]
        )

        self.assertEqual(summary["status"], "WU_WEB_MARKET_ALIGNED")
        self.assertEqual(summary["market_wu_web_match_rate"], 1.0)

    def test_shadow_journal_seeded_until_forward_snapshots_exist(self):
        summary = summarize_shadow_journal(
            [
                {
                    "local_date": f"2026-04-{day:02d}",
                    "market_matches_wu_web_v1": "true",
                    "wu_web_matches_iem": "true",
                    "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                }
                for day in range(1, 31)
            ]
        )

        self.assertEqual(summary["status"], "SEEDED_COLLECTING_FORWARD")
        self.assertEqual(summary["forward_snapshot_entries"], 0)
