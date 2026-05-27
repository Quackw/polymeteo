from __future__ import annotations

from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts.update_wellington_shadow_journal import build_journal_entry, merge_entries, summarize_journal


def _valid_time_gmt(local_date: str, hour: int) -> int:
    dt = datetime.fromisoformat(f"{local_date}T{hour:02d}:00:00").replace(tzinfo=ZoneInfo("Pacific/Auckland"))
    return int(dt.timestamp())


class WellingtonShadowJournalTests(TestCase):
    def test_journal_entry_uses_wu_web_v1_as_closeout_source(self):
        payload = {
            "observations": [
                {"valid_time_gmt": _valid_time_gmt("2026-05-12", 9), "temp": 15.8, "obs_name": "Wellington"},
                {"valid_time_gmt": _valid_time_gmt("2026-05-12", 14), "temp": 16.2, "obs_name": "Wellington"},
            ]
        }

        with patch(
            "scripts.update_wellington_shadow_journal.market_rows_by_date",
            return_value={
                "2026-05-12": {
                    "winning_bucket": "16°C",
                    "winning_slug": "highest-temperature-in-wellington-on-may-12-2026-16c",
                    "winning_position": "inner",
                }
            },
        ), patch(
            "scripts.update_wellington_shadow_journal.iem_rows_by_date",
            return_value={"2026-05-12": {"daily_max_c": "16.2"}},
        ), patch(
            "scripts.update_wellington_shadow_journal.wu_v3_rows_by_date",
            return_value={"2026-05-12": {"wu_max_c": "18.0", "wu_bucket": "18"}},
        ):
            row = build_journal_entry("2026-05-12", payload, updated_at_utc="2026-05-13T00:00:00+00:00")

        self.assertEqual(row["settlement_source"], "WU_WEB_V1_AIRPORT_HISTORICAL")
        self.assertEqual(row["trade_permission"], "shadow_only")
        self.assertEqual(row["market_matches_wu_web_v1"], "true")
        self.assertEqual(row["wu_web_matches_iem"], "true")
        self.assertEqual(row["market_matches_wu_v3_api"], "false")
        self.assertEqual(row["closeout_status"], "matched_wu_web_market_iem")

    def test_merge_preserves_forward_snapshot_notes(self):
        existing = [
            {
                "local_date": "2026-05-12",
                "forecast_snapshot_status": "captured_pre_closeout",
                "operator_notes": "reviewed",
            }
        ]
        incoming = [
            {
                "local_date": "2026-05-12",
                "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                "operator_notes": "",
                "market_matches_wu_web_v1": "true",
            }
        ]

        merged = merge_entries(existing, incoming)

        self.assertEqual(merged[0]["forecast_snapshot_status"], "captured_pre_closeout")
        self.assertEqual(merged[0]["operator_notes"], "reviewed")
        self.assertEqual(merged[0]["market_matches_wu_web_v1"], "true")

    def test_summary_marks_seeded_but_not_trade_ready_without_forward_days(self):
        rows = [
            {
                "local_date": f"2026-04-{day:02d}",
                "market_matches_wu_web_v1": "true",
                "wu_web_matches_iem": "true",
                "forecast_snapshot_status": "missing_forward_runtime_snapshot",
            }
            for day in range(1, 31)
        ]

        summary = summarize_journal(rows)

        self.assertEqual(summary["status"], "SEEDED_COLLECTING_FORWARD")
        self.assertEqual(summary["market_wu_web_match_rate"], 1.0)
        self.assertEqual(summary["forward_snapshot_entries"], 0)
