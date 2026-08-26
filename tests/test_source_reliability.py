import unittest

from evidence.project_source_reliability import (
    build_settlement_verification_rows,
    build_support_maturity_rows,
    classify_odds_fetch_result,
    evidence_maturity_label,
    settlement_verification_snapshot,
    source_maturity_label,
    summarize_odds_run,
)


class SourceReliabilityTests(unittest.TestCase):
    def test_classify_odds_fetch_result_marks_inactive_market_without_failure(self):
        result = classify_odds_fetch_result(
            had_network_error=False,
            active_market_found=False,
            extracted_quote_count=0,
            had_cached_context=False,
        )
        self.assertEqual(result["city_odds_state"], "inactive_market")
        self.assertEqual(result["source_bucket"], "inactive_market")

    def test_classify_odds_fetch_result_uses_cached_context_when_fetch_fails(self):
        result = classify_odds_fetch_result(
            had_network_error=True,
            active_market_found=False,
            extracted_quote_count=0,
            had_cached_context=True,
        )
        self.assertEqual(result["city_odds_state"], "cached_context_only")
        self.assertEqual(result["source_bucket"], "context_only")
        self.assertTrue(result["uses_cached_context"])

    def test_summarize_odds_run_marks_no_market_window_as_standby(self):
        summary = summarize_odds_run(
            [
                {"source_bucket": "inactive_market"},
                {"source_bucket": "inactive_market"},
            ]
        )
        self.assertEqual(summary["status"], "standby")
        self.assertEqual(summary["mode"], "no_active_market_window")

    def test_settlement_verification_snapshot_blocks_mismatch(self):
        snapshot = settlement_verification_snapshot(
            {
                "resolution_mode": "wu_daily_history_finalized",
                "temperature_truth_contract_status": "blocked_by_source_mismatch",
                "temperature_alert_status": "pending_settlement_confirmation",
                "temperature_source_divergence_status": "proxy_above_settlement",
                "wu_history_confirm_status": "current_day_summary_open",
                "wu_history_finalized": False,
            }
        )
        self.assertEqual(snapshot["settlement_verification_state"], "mismatch_detected")
        self.assertEqual(snapshot["city_truth_check"], "fail")

    def test_settlement_verification_snapshot_passes_finalized_wu_row(self):
        snapshot = settlement_verification_snapshot(
            {
                "resolution_mode": "wu_daily_history_finalized",
                "temperature_truth_contract_status": "market_confirmed",
                "temperature_alert_status": "market_confirmed_max",
                "temperature_source_divergence_status": "aligned",
                "wu_history_confirm_status": "finalized_confirmed",
                "wu_history_finalized": True,
            }
        )
        self.assertEqual(snapshot["settlement_verification_state"], "verified_finalized")
        self.assertEqual(snapshot["settlement_verification_label"], "primary-ready")

    def test_source_maturity_label_keeps_weather_core_primary_ready(self):
        self.assertEqual(
            source_maturity_label(
                "metar_pipeline",
                {"status": "fresh", "current_mode": "noaa_primary"},
            ),
            "primary-ready",
        )

    def test_source_maturity_label_marks_stale_support_as_needs_verification(self):
        self.assertEqual(
            source_maturity_label(
                "odds",
                {"status": "partial", "current_mode": "cached_context_only"},
            ),
            "needs verification",
        )

    def test_evidence_maturity_label_maps_backfill_only(self):
        self.assertEqual(evidence_maturity_label("backfill_only"), "backfill-only")
        self.assertEqual(evidence_maturity_label("live_support_seen"), "support-only")

    def test_support_maturity_rows_include_runtime_and_city_evidence(self):
        rows = build_support_maturity_rows(
            runtime_snapshot={
                "sources": {
                    "metar_pipeline": {"status": "fresh", "current_mode": "noaa_primary"},
                    "odds": {"status": "partial", "current_mode": "cached_context_only"},
                }
            },
            watchlist_rows=[
                {"icao": "RJTT", "evidence_state": "backfill_only", "ops_tag": "no-trade", "operator_summary": "caution"},
            ],
        )
        self.assertTrue(any(row["name"] == "metar_pipeline" and row["maturity_label"] == "primary-ready" for row in rows))
        self.assertTrue(any(row["name"] == "odds" and row["maturity_label"] == "needs verification" for row in rows))
        self.assertTrue(any(row["name"] == "RJTT" and row["maturity_label"] == "backfill-only" for row in rows))

    def test_build_settlement_verification_rows_uses_trade_feed_city_fields(self):
        rows = build_settlement_verification_rows(
            {
                "cities": [
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "resolution_mode": "wu_daily_history_finalized",
                        "day_max": 17.0,
                        "market_reference_max_c": 16.0,
                        "wu_history_summary_max_c": 16.0,
                        "temperature_truth_contract_status": "blocked_by_source_mismatch",
                        "temperature_alert_status": "pending_settlement_confirmation",
                        "temperature_source_divergence_status": "proxy_above_settlement",
                        "wu_history_confirm_status": "current_day_summary_open",
                        "wu_history_finalized": False,
                        "temperature_source_divergence_c": 1.0,
                    }
                ]
            }
        )
        self.assertEqual(rows[0]["settlement_verification_state"], "mismatch_detected")
        self.assertTrue(rows[0]["mismatch_detected"])


if __name__ == "__main__":
    unittest.main()
