import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import trading.project_trade_feed as trade_feed
from trading.project_trade_feed import _safe_float, _write_json_atomically, build_trade_feed_entry, top_trade_candidates


class TradeFeedTests(unittest.TestCase):
    def test_build_trade_feed_entry_prefers_latest_signal_fields(self):
        checked_at = datetime(2026, 4, 22, 10, 31, tzinfo=timezone.utc)
        entry = build_trade_feed_entry(
            "LTFM",
            "Istanbul",
            {
                "day_max": 14.1,
                "model_max_avg": 15.8,
                "confidence": 82,
                "odds_status": "live_quotes",
                "odds_context_status": "live",
                "odds_last_checked_at": checked_at,
                "last_decision_info": {"decision": "BUY", "reason": "edge confirmed", "score": 0.71},
                "last_edge_info": {
                    "contract_label": "≥15",
                    "edge_pct": 0.14,
                    "market_prob": 0.34,
                    "our_prob": 0.48,
                    "boundary_margin": 0.8,
                },
                "last_signal_snapshot": {
                    "timestamp_utc": "10:30",
                    "resolution_mode": "wu_daily_history_finalized",
                    "resolution_status": "wu_history_open_day_unfinalized",
                    "resolution_guard_blocked": True,
                    "resolution_guard_reason": "daily history finalization required",
                },
                "best_signal_snapshot": {"timestamp_utc": "10:30", "decision": "BUY", "edge_pct": 0.14},
                "last_wu_history_confirm": {
                    "target_local_date": "2026-04-22",
                    "confirm_status": "current_day_summary_open",
                    "finalized": False,
                    "source_confirmed_intraday": True,
                    "source_summary_max_c": 16.0,
                    "source_summary_bucket": 16,
                    "confirm_reason": "source row open-day",
                },
            },
            {
                "preview_verdict": "needs_review",
                "preview_status": "preview_candidate",
                "allowed_mode": "preview",
                "blocking_gates": "promotion_ceiling",
                "blocking_reason": "blocked at preview ceiling",
                "preview_last_changed_at_utc": "2026-04-22T07:10:00Z",
                "preview_last_seen_at_utc": "2026-04-22T07:11:00Z",
                "preview_cycles_in_state": 3,
                "preview_transition_count": 2,
            },
        )
        self.assertEqual(entry["icao"], "LTFM")
        self.assertEqual(entry["city"], "Istanbul")
        self.assertEqual(entry["decision"], "BUY")
        self.assertEqual(entry["contract_label"], "≥15")
        self.assertAlmostEqual(entry["edge_pct"], 0.14)
        self.assertEqual(entry["preview_verdict"], "needs_review")
        self.assertEqual(entry["preview_status"], "preview_candidate")
        self.assertEqual(entry["preview_cycles_in_state"], 3)
        self.assertEqual(entry["preview_transition_count"], 2)
        self.assertEqual(entry["odds_status"], "live_quotes")
        self.assertEqual(entry["odds_context_status"], "live")
        self.assertEqual(entry["odds_last_checked_at"], "2026-04-22T10:31:00+00:00")
        self.assertEqual(entry["resolution_mode"], "wu_daily_history_finalized")
        self.assertEqual(entry["resolution_status"], "wu_history_open_day_unfinalized")
        self.assertTrue(entry["resolution_guard_blocked"])
        self.assertEqual(entry["wu_history_target_local_date"], "2026-04-22")
        self.assertEqual(entry["wu_history_confirm_status"], "current_day_summary_open")
        self.assertFalse(entry["wu_history_finalized"])
        self.assertTrue(entry["wu_history_source_confirmed_intraday"])
        self.assertEqual(entry["wu_history_summary_max_c"], 16.0)
        self.assertEqual(entry["wu_history_summary_bucket"], 16)
        self.assertEqual(entry["market_reference_max_c"], 16.0)
        self.assertEqual(entry["market_reference_bucket"], 16)
        self.assertEqual(entry["market_reference_source"], "wu_daily_history_summary")
        self.assertEqual(entry["market_reference_status"], "wu_source_open_day")
        self.assertFalse(entry["market_reference_finalized"])
        self.assertEqual(entry["temperature_truth_max_c"], 16.0)
        self.assertEqual(entry["temperature_truth_bucket"], 16)
        self.assertEqual(entry["temperature_truth_source"], "wu_daily_history_summary")
        self.assertEqual(entry["temperature_truth_status"], "wu_source_open_day")
        self.assertEqual(entry["temperature_decision_ladder"], "confirmed")
        self.assertEqual(entry["temperature_alert_status"], "pending_settlement_confirmation")
        self.assertFalse(entry["temperature_hard_max_alert_allowed"])
        self.assertEqual(entry["temperature_source_divergence_c"], -1.9)
        self.assertEqual(entry["temperature_source_divergence_status"], "settlement_above_proxy")
        self.assertTrue(entry["temperature_truth_watchlist"])
        self.assertEqual(entry["temperature_truth_confidence_band"], "high")
        self.assertEqual(entry["hot_alert_state"], "stale/blocked")
        self.assertEqual(entry["pre_alert_state"], "none")
        self.assertTrue(entry["hot_market_active"])
        self.assertEqual(entry["hot_market_tier"], "warm")
        self.assertEqual(entry["hot_market_poll_interval_sec"], 30)
        self.assertFalse(entry["hot_market_watch_window_active"])
        self.assertEqual(entry["hot_market_threshold_pressure_band"], "low")
        self.assertIsNone(entry["hot_market_short_temp_rate_c_per_h"])
        self.assertEqual(entry["settlement_verification_state"], "mismatch_detected")
        self.assertEqual(entry["settlement_verification_label"], "needs verification")
        self.assertEqual(entry["settlement_truth_check"], "fail")
        self.assertEqual(entry["transition_trace_state"], "blocked")
        self.assertEqual(entry["transition_loss_reason"], "blocked_by_source_mismatch")
        self.assertFalse(entry["pending_alert_expected"])
        self.assertFalse(entry["confirmed_alert_expected"])

    def test_top_trade_candidates_prefers_buy_with_larger_edge(self):
        ranked = top_trade_candidates(
            {
                "cities": [
                    {"icao": "UUWW", "decision": "WAIT", "edge_pct": 0.11, "decision_score": 0.6},
                    {"icao": "LLBG", "decision": "BUY", "edge_pct": 0.09, "decision_score": 0.5},
                    {"icao": "LTFM", "decision": "BUY", "edge_pct": 0.17, "decision_score": 0.8},
                ]
            }
        )
        self.assertEqual(ranked[0]["icao"], "LTFM")
        self.assertEqual(ranked[1]["icao"], "LLBG")

    def test_safe_float_rejects_non_finite_values(self):
        self.assertIsNone(_safe_float(float("nan")))
        self.assertIsNone(_safe_float(float("inf")))
        self.assertIsNone(_safe_float(float("-inf")))

    def test_write_json_atomically_normalizes_datetime_and_nan(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "trade_feed.json"
            _write_json_atomically(
                target,
                {
                    "checked_at": datetime(2026, 4, 23, 14, 22, 56, tzinfo=timezone.utc),
                    "edge_pct": float("nan"),
                    "nested": {"score": float("inf")},
                },
            )
            payload = json.loads(target.read_text())
        self.assertEqual(payload["checked_at"], "2026-04-23T14:22:56+00:00")
        self.assertIsNone(payload["edge_pct"])
        self.assertIsNone(payload["nested"]["score"])

    def test_atomic_writer_supports_overlapping_preview_publishers(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "polytrade_signals.json"

            def publish(writer: int) -> None:
                for generation in range(20):
                    _write_json_atomically(
                        target,
                        {"writer": writer, "generation": generation},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(publish, (1, 2)))

            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertIn(payload["writer"], (1, 2))
            self.assertEqual(payload["generation"], 19)
            self.assertEqual(
                list(target.parent.glob(f".{target.name}.*.tmp")), []
            )

    def test_export_trade_feed_writes_monitoring_from_repo_root(self):
        captured = {}

        def fake_monitoring(*, repo_root, preview_rows=None, trade_feed_payload=None):
            captured["repo_root"] = repo_root
            captured["preview_rows"] = list(preview_rows or [])
            captured["city_count"] = (trade_feed_payload or {}).get("city_count")

        with (
            patch.object(trade_feed, "refresh_wu_history_confirm_cache"),
            patch.object(trade_feed, "write_runtime_preview_gate_outputs", return_value={"rows_by_icao": {}}),
            patch.object(trade_feed, "_write_json_atomically"),
            patch.object(trade_feed, "write_runtime_settlement_alignment_outputs"),
            patch.object(trade_feed, "write_runtime_temperature_safety_outputs"),
            patch.object(trade_feed, "write_live_monitoring_outputs", side_effect=fake_monitoring),
        ):
            payload = trade_feed.export_trade_feed({}, {}, refresh_settlement=False)

        self.assertEqual(payload["city_count"], 0)
        self.assertEqual(captured["city_count"], 0)
        self.assertEqual(captured["preview_rows"], [])
        self.assertEqual(captured["repo_root"], Path(trade_feed.__file__).resolve().parents[1])


if __name__ == "__main__":
    unittest.main()
