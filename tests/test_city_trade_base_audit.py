from __future__ import annotations

import csv
import tempfile
from unittest import TestCase
from unittest.mock import patch

from scripts import audit_city_trade_bases as audit
from scripts.audit_city_trade_bases import classify_station, source_url_matches_station, station_wu_location_matches


class CityTradeBaseAuditTests(TestCase):
    def test_wu_location_must_match_icao(self):
        self.assertEqual(station_wu_location_matches("NZWN", {"wu_location": "NZWN:9:NZ"}), "true")
        self.assertEqual(station_wu_location_matches("NZWN", {"wu_location": "NZOH:9:NZ"}), "false")
        self.assertEqual(station_wu_location_matches("UUWW", {}), "n/a")

    def test_hko_source_url_matches_weather_gov_hk(self):
        self.assertTrue(source_url_matches_station("HKO", {"source_url": "https://www.weather.gov.hk/en/cis/climat.htm"}))

    def test_klga_source_url_matches_wunderground_station(self):
        self.assertTrue(source_url_matches_station("KLGA", {"source_url": "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA"}))

    def test_klax_source_url_matches_wunderground_station(self):
        self.assertTrue(source_url_matches_station("KLAX", {"source_url": "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX"}))

    def test_ksea_source_url_matches_wunderground_station(self):
        self.assertTrue(source_url_matches_station("KSEA", {"source_url": "https://www.wunderground.com/history/daily/us/wa/seatac/KSEA"}))

    def test_alert_enabled_base_is_ok_when_artifacts_exist(self):
        row = classify_station(
            icao="UUWW",
            cfg={"source_url": "https://www.weather.gov/wrh/timeseries?site=UUWW", "polymarket_city": "moscow"},
            active=("UUWW",),
            alerts=("UUWW",),
            closeout_evidence_status="not_required_for_current_audit",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "TRADE_ALERT_BASE_OK")
        self.assertEqual(row["trade_use_now"], "trade_alert_enabled")

    def test_shadow_alert_enabled_is_config_error(self):
        row = classify_station(
            icao="NZWN",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/nz/wellington/NZWN",
                "polymarket_city": "wellington",
                "shadow_mode": True,
                "wu_location": "NZWN:9:NZ",
            },
            active=("NZWN",),
            alerts=("NZWN",),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:30/30;iem=30/30;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "BASE_CONFIG_ERROR")
        self.assertIn("shadow_station_has_trade_alerts", row["issues"])

    def test_shadow_wu_web_aligned_still_requires_forward_collection(self):
        row = classify_station(
            icao="RKPK",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/kr/busan/RKPK",
                "polymarket_city": "busan",
                "shadow_mode": True,
                "wu_location": "RKPK:9:KR",
            },
            active=("RKPK",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")

    def test_hko_shadow_can_use_vhhh_support_artifact_without_url_icao(self):
        row = classify_station(
            icao="HKO",
            cfg={
                "source_url": "https://www.weather.gov.hk/en/cis/climat.htm",
                "source": "Hong Kong Observatory Daily Extract",
                "polymarket_city": "hong-kong",
                "shadow_mode": True,
            },
            active=(),
            alerts=(),
            closeout_evidence_status="not_required_for_current_audit",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=None,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF")
        self.assertNotIn("source_url_missing_icao", row["issues"])

    def test_hko_aligned_shadow_still_requires_forward_collection(self):
        row = classify_station(
            icao="HKO",
            cfg={
                "source_url": "https://www.weather.gov.hk/en/cis/climat.htm",
                "source": "Hong Kong Observatory Daily Extract",
                "polymarket_city": "hong-kong",
                "shadow_mode": True,
            },
            active=(),
            alerts=(),
            closeout_evidence_status="hko_aligned_seeded_forward_required:56/58;hka=6/16;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=None,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")

    def test_fast_artifact_refresh_reuses_existing_runtime_counts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = audit.Path(tmpdir)
            analysis = root / "reports" / "analysis"
            analysis.mkdir(parents=True)
            runtime_path = root / "polymeteo_unified.py"
            audit_csv = analysis / "city_trade_base_audit.csv"
            runtime_path.write_text(
                "STATIONS = {'KBKF': {'name': 'Denver', 'polymarket_city': 'denver', "
                "'shadow_mode': True, "
                "'source_url': 'https://www.wunderground.com/history/daily/us/co/aurora/KBKF', "
                "'wu_location': 'KBKF:9:US'}}\n"
                "TELEGRAM_ACTIVE_ICAOS = ()\n"
                "TELEGRAM_ALERT_ICAOS = ()\n",
                encoding="utf-8",
            )
            for name in [
                "KBKF_hourly_archive.csv",
                "KBKF_daily_max_series.csv",
            ]:
                (analysis / name).write_text("date,value\n2026-06-01,1\n", encoding="utf-8")
            (analysis / "KBKF_forecast_error_memory.csv").write_text(
                "local_date,forecast_error_c\n2026-06-01,0.4\n2026-06-02,\n",
                encoding="utf-8",
            )
            with audit_csv.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=audit.CSV_FIELDS)
                writer.writeheader()
                writer.writerow(
                    {
                        "icao": "KBKF",
                        "runtime_snapshot_days": "3",
                        "runtime_latest_snapshot_utc": "2026-06-09T01:00:00Z",
                    }
                )

            with (
                patch.object(audit, "ANALYSIS_DIR", analysis),
                patch.object(audit, "AUDIT_CSV_PATH", audit_csv),
                patch.object(
                    audit,
                    "read_runtime_assignments",
                    return_value={
                        "STATIONS": {
                            "KBKF": {
                                "name": "Denver",
                                "polymarket_city": "denver",
                                "shadow_mode": True,
                                "source_url": "https://www.wunderground.com/history/daily/us/co/aurora/KBKF",
                                "wu_location": "KBKF:9:US",
                            }
                        },
                        "TELEGRAM_ACTIVE_ICAOS": (),
                        "TELEGRAM_ALERT_ICAOS": (),
                    },
                ),
                patch.object(audit, "build_station_day_runtime_index") as build_index,
            ):
                build_index.side_effect = AssertionError("runtime scan should not run in fast refresh")
                rows = audit.build_audit_rows(fast_artifact_refresh=True)

            row = rows[0]
            self.assertEqual(row["icao"], "KBKF")
            self.assertEqual(row["hourly_rows"], 1)
            self.assertEqual(row["daily_rows"], 1)
            self.assertEqual(row["forecast_error_rows"], 1)
            self.assertEqual(row["runtime_snapshot_days"], 3)
            self.assertEqual(row["base_status"], "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF")
            self.assertNotIn("missing_hourly_archive", row["issues"])

    def test_forecast_error_rows_count_only_usable_error_values(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = audit.Path(tmpdir) / "memory.csv"
            path.write_text(
                "local_date,forecast_error_c,forecast_error,error\n"
                "2026-06-01,0.4,,\n"
                "2026-06-02,,,\n"
                "2026-06-03,,0.1,\n"
                "2026-06-04,,,0.0\n",
                encoding="utf-8",
            )

            self.assertEqual(audit.count_forecast_error_rows(path), 3)

    def test_nyc_wu_web_aligned_shadow_still_requires_forward_collection(self):
        row = classify_station(
            icao="KLGA",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
                "polymarket_city": "nyc",
                "shadow_mode": True,
                "wu_location": "KLGA:9:US",
            },
            active=("KLGA",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")

    def test_shadow_base_reports_missing_runtime_forward_snapshots(self):
        row = classify_station(
            icao="KSEA",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/us/wa/seatac/KSEA",
                "polymarket_city": "seattle",
                "shadow_mode": True,
                "wu_location": "KSEA:9:US",
            },
            active=("KSEA",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
            runtime_snapshot_days=0,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertIn("missing_runtime_forward_snapshots", row["issues"])

    def test_los_angeles_wu_web_aligned_shadow_still_requires_forward_collection(self):
        row = classify_station(
            icao="KLAX",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX",
                "polymarket_city": "los-angeles",
                "shadow_mode": True,
                "wu_location": "KLAX:9:US",
            },
            active=("KLAX",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:40/40;iem=40/40;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")

    def test_wu_web_shadow_is_not_blocked_by_support_comparator_drift(self):
        row = classify_station(
            icao="KLAX",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX",
                "polymarket_city": "los-angeles",
                "shadow_mode": True,
                "wu_location": "KLAX:9:US",
            },
            active=("KLAX",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:51/51;iem=48/51;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")

    def test_seoul_iem_aligned_shadow_still_requires_forward_collection(self):
        row = classify_station(
            icao="RKSI",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/kr/seoul/RKSI",
                "polymarket_city": "seoul",
                "shadow_mode": True,
                "wu_location": "RKSI:9:KR",
            },
            active=("RKSI",),
            alerts=(),
            closeout_evidence_status="iem_aligned_seeded_forward_required:60/60;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
            runtime_snapshot_days=0,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")
        self.assertIn("missing_runtime_forward_snapshots", row["issues"])

    def test_seoul_iem_review_is_not_reported_as_missing_proof(self):
        row = classify_station(
            icao="RKSI",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/kr/seoul/RKSI",
                "polymarket_city": "seoul",
                "shadow_mode": True,
                "wu_location": "RKSI:9:KR",
            },
            active=("RKSI",),
            alerts=(),
            closeout_evidence_status="iem_review_required:110/130;forward=8",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
            runtime_snapshot_days=8,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")

    def test_seattle_wu_web_aligned_shadow_still_requires_forward_collection(self):
        row = classify_station(
            icao="KSEA",
            cfg={
                "source_url": "https://www.wunderground.com/history/daily/us/wa/seatac/KSEA",
                "polymarket_city": "seattle",
                "shadow_mode": True,
                "wu_location": "KSEA:9:US",
            },
            active=("KSEA",),
            alerts=(),
            closeout_evidence_status="wu_web_aligned_seeded_forward_required:40/40;iem=38/40;forward=0",
            hourly_rows=100,
            daily_rows=100,
            forecast_error_rows=100,
        )

        self.assertEqual(row["base_status"], "SHADOW_BASE_OK_FORWARD_REQUIRED")
        self.assertEqual(row["trade_use_now"], "do_not_trade_alerts_gated")
