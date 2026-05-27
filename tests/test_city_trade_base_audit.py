from __future__ import annotations

from unittest import TestCase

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
