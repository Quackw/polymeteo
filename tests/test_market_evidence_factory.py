import json
import tempfile
import unittest
from pathlib import Path

from experiments.project_market_evidence_factory import (
    append_market_evidence_ledger,
    build_anomaly_guard_rows,
    build_edge_score_rows,
    build_market_evidence_snapshot_rows,
    build_settlement_evidence_rows,
    classify_snapshot_phase,
    detect_market_price_jump,
    detect_neighbor_divergence,
    detect_temperature_jump,
    settlement_factor_for,
)


class MarketEvidenceFactoryTests(unittest.TestCase):
    def test_build_market_snapshot_rows_from_runtime_payload(self):
        payload = {
            "generated_at_utc": "2026-04-26T18:00:00Z",
            "cities": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "contract_label": "27",
                    "market_prob": 0.42,
                    "our_prob": 0.61,
                    "edge_pct": 0.19,
                    "odds_status": "live_quotes",
                    "temperature_truth_contract_status": "market_confirmed",
                    "settlement_truth_check": "pass",
                    "confidence": 70,
                }
            ],
        }

        rows = build_market_evidence_snapshot_rows(payload)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["icao"], "LLBG")
        self.assertEqual(rows[0]["snapshot_phase"], "post_peak")
        self.assertEqual(rows[0]["evidence_use"], "market_evidence_allowed")
        self.assertEqual(rows[0]["edge_direction"], "our_yes_above_market")

    def test_append_market_evidence_ledger_deduplicates_snapshot_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            rows = [{"snapshot_id": "a", "icao": "LLBG"}, {"snapshot_id": "a", "icao": "LLBG"}]

            first = append_market_evidence_ledger(path, rows)
            second = append_market_evidence_ledger(path, rows)

            self.assertEqual(first, 1)
            self.assertEqual(second, 0)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)

    def test_build_settlement_evidence_marks_mismatch(self):
        rows = build_settlement_evidence_rows(
            [
                {
                    "row_id": "x",
                    "date_local": "2026-04-25",
                    "icao": "EGLC",
                    "issued_display_tmax": 10.0,
                    "actual_daymax": 18.0,
                    "source_conflict_flags_at_issue": ["wu_metar_divergence"],
                }
            ]
        )

        self.assertEqual(rows[0]["reconstruction_match"], "no")
        self.assertEqual(rows[0]["settlement_use"], "mismatch_review")

    def test_anomaly_guard_flags_source_divergence_and_false_upside(self):
        rows = build_anomaly_guard_rows(
            [
                {
                    "row_id": "x",
                    "date_local": "2026-04-25",
                    "icao": "EGLC",
                    "issued_at_utc": "2026-04-25T18:00:00Z",
                    "tmax_absolute_error": 3.0,
                    "source_conflict_flags_at_issue": ["wu_metar_divergence"],
                    "false_upside_after_closeout_flag": True,
                }
            ]
        )
        types = {row["anomaly_type"] for row in rows}

        self.assertIn("settlement_reconstruction_gap", types)
        self.assertIn("source_divergence", types)
        self.assertIn("false_upside_after_closeout", types)

    def test_temperature_jump_detector_flags_impossible_rate(self):
        result = detect_temperature_jump(previous_temp_c=10, next_temp_c=14, minutes_between=20)

        self.assertTrue(result["anomaly"])
        self.assertEqual(result["type"], "impossible_temperature_jump")

    def test_market_price_jump_detector_flags_rapid_reprice(self):
        result = detect_market_price_jump(previous_price=0.2, next_price=0.75, minutes_between=12)

        self.assertTrue(result["anomaly"])
        self.assertEqual(result["type"], "rapid_market_reprice")

    def test_neighbor_divergence_detector_flags_single_station_outlier(self):
        result = detect_neighbor_divergence(station_temp_c=18, neighbor_temps_c=[13, 14, 14.5])

        self.assertTrue(result["anomaly"])
        self.assertEqual(result["type"], "neighbor_temperature_divergence")

    def test_edge_score_is_gated_by_settlement_watch(self):
        market_rows = [
            {
                "icao": "LTAC",
                "city": "Ankara",
                "contract_label": "21",
                "market_prob": "0.3",
                "our_prob": "0.65",
                "edge_fraction": "0.35",
                "settlement_truth_check": "watch",
                "settlement_verification_state": "verified_open_day",
                "odds_status": "live_quotes",
                "confidence": "70",
            }
        ]

        scored = build_edge_score_rows(market_rows, [])

        self.assertEqual(scored[0]["operator_bucket"], "watch_only_settlement_gate")
        self.assertIn("settlement evidence", scored[0]["recommendation"])

    def test_edge_score_blocks_high_anomaly_city(self):
        market_rows = [
            {
                "icao": "EGLC",
                "city": "London",
                "contract_label": "18",
                "market_prob": "0.3",
                "our_prob": "0.7",
                "edge_fraction": "0.4",
                "edge_direction": "our_yes_above_market",
                "snapshot_date_utc": "2026-04-26",
                "settlement_truth_check": "pass",
                "settlement_verification_state": "verified_direct",
                "odds_status": "live_quotes",
                "confidence": "80",
            }
        ]
        anomaly_rows = [{"icao": "EGLC", "date_local": "2026-04-26", "severity": "high"}]

        scored = build_edge_score_rows(market_rows, anomaly_rows)

        self.assertEqual(scored[0]["operator_bucket"], "do_not_trade_anomaly")

    def test_old_anomaly_does_not_block_current_snapshot(self):
        market_rows = [
            {
                "icao": "EGLC",
                "city": "London",
                "contract_label": "18",
                "market_prob": "0.3",
                "our_prob": "0.7",
                "edge_fraction": "0.4",
                "edge_direction": "our_yes_above_market",
                "snapshot_date_utc": "2026-04-26",
                "settlement_truth_check": "pass",
                "settlement_verification_state": "verified_direct",
                "odds_status": "live_quotes",
                "confidence": "80",
            }
        ]
        anomaly_rows = [{"icao": "EGLC", "date_local": "2026-04-22", "severity": "high"}]

        scored = build_edge_score_rows(market_rows, anomaly_rows)

        self.assertNotEqual(scored[0]["operator_bucket"], "do_not_trade_anomaly")
        self.assertEqual(scored[0]["anomaly_risk"], "normal")

    def test_settlement_factor(self):
        self.assertEqual(settlement_factor_for("pass", ""), 1.0)
        self.assertEqual(settlement_factor_for("watch", "verified_open_day"), 0.45)
        self.assertEqual(settlement_factor_for("fail", ""), 0.0)

    def test_snapshot_phase_uses_closeout_before_confirmed(self):
        self.assertEqual(classify_snapshot_phase({"issued_phase": "closing_day", "temperature_truth_contract_status": "market_confirmed"}), "closeout")


if __name__ == "__main__":
    unittest.main()
