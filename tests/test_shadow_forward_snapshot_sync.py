from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts.audit_city_trade_bases import CLOSEOUT_SHADOW_JOURNALS, read_runtime_assignments
from scripts.sync_shadow_forward_snapshots import JOURNALS, apply_runtime_forward_snapshots_to_rows


class ShadowForwardSnapshotSyncTests(TestCase):
    def test_central_sync_covers_all_closeout_shadow_journals(self) -> None:
        stations = read_runtime_assignments().get("STATIONS") or {}
        journal_stations = {icao for icao in CLOSEOUT_SHADOW_JOURNALS if icao in stations}
        synced_stations = {binding.station for binding in JOURNALS}

        self.assertFalse(journal_stations - synced_stations)

    def test_central_sync_covers_recent_shadow_cities(self) -> None:
        labels = {binding.label: binding.station for binding in JOURNALS}

        self.assertEqual(labels["austin"], "KAUS")
        self.assertEqual(labels["dallas"], "KDAL")
        self.assertEqual(labels["milan"], "LIMC")
        self.assertEqual(labels["seoul"], "RKSI")
        self.assertEqual(labels["shenzhen"], "ZGSZ")
        self.assertEqual(labels["taipei"], "RCSS")

    def test_runtime_snapshot_updates_existing_closeout_row(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_dir = Path(tmp)
            (snapshot_dir / "2026-05-13.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp_utc": "2026-05-13T09:15:00+00:00",
                        "local_date": "2026-05-13",
                        "icao": "NZWN",
                        "forecast": {"final_max": 14.2, "outcome": "14°C"},
                        "observed": {"day_max": 14.0},
                        "market": {"odds": {"14": 0.55}, "polymarket_url": "https://example.test"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            rows, summary = apply_runtime_forward_snapshots_to_rows(
                [
                    {
                        "local_date": "2026-05-13",
                        "city": "Wellington",
                        "station": "NZWN",
                        "journal_phase": "backfilled_closeout_seed",
                        "market_winning_bucket": "14°C",
                        "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                        "live_snapshot_status": "missing_forward_runtime_snapshot",
                        "market_snapshot_status": "settled_market_backfill",
                    }
                ],
                station="NZWN",
                city="Wellington",
                fields=[
                    "local_date",
                    "city",
                    "station",
                    "journal_phase",
                    "market_winning_bucket",
                    "forecast_snapshot_status",
                    "live_snapshot_status",
                    "market_snapshot_status",
                    "operator_notes",
                ],
                settlement_source="WU_WEB_V1_AIRPORT_HISTORICAL",
                snapshot_dir=snapshot_dir,
            )

        self.assertEqual(summary["forward_snapshot_entries"], 1)
        self.assertEqual(rows[0]["forecast_snapshot_status"], "captured_runtime_forecast_snapshot")
        self.assertEqual(rows[0]["live_snapshot_status"], "captured_runtime_live_snapshot")
        self.assertEqual(rows[0]["market_snapshot_status"], "captured_runtime_market_snapshot")
        self.assertTrue(rows[0]["operator_notes"].startswith("forward_runtime:"))

    def test_runtime_only_day_is_added_before_closeout_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_dir = Path(tmp)
            (snapshot_dir / "2026-05-14.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp_utc": "2026-05-14T02:00:00+00:00",
                        "local_date": "2026-05-14",
                        "icao": "RKPK",
                        "forecast": {"final_max": 25.0},
                        "observed": {"day_max": 20.0},
                        "market": {"polymarket_url": "https://example.test"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            rows, summary = apply_runtime_forward_snapshots_to_rows(
                [],
                station="RKPK",
                city="Busan",
                fields=[
                    "local_date",
                    "city",
                    "station",
                    "journal_phase",
                    "trade_permission",
                    "settlement_source",
                    "closeout_status",
                    "forecast_snapshot_status",
                    "live_snapshot_status",
                    "market_snapshot_status",
                    "manual_review_status",
                    "operator_notes",
                ],
                settlement_source="WU_WEB_V1_AIRPORT_HISTORICAL",
                snapshot_dir=snapshot_dir,
            )

        self.assertEqual(summary["added_dates"], ["2026-05-14"])
        self.assertEqual(rows[0]["journal_phase"], "forward_runtime_snapshot")
        self.assertEqual(rows[0]["closeout_status"], "pending_closeout")
        self.assertEqual(rows[0]["market_snapshot_status"], "captured_runtime_market_without_odds")
