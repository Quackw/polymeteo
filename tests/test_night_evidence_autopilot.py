import unittest

from experiments.night_evidence_autopilot import city_error_memory
from experiments.project_night_evidence_autopilot import (
    build_card_truth_qa_rows,
    build_city_error_memory_rows,
    build_source_latency_rows,
    city_trust_label,
    classify_error_pattern,
    classify_source_speed_profile,
    render_operator_morning_brief,
)


class NightEvidenceAutopilotTests(unittest.TestCase):
    def test_city_error_memory_helpers_are_reexported_from_canonical_module(self):
        self.assertIs(classify_error_pattern, city_error_memory.classify_error_pattern)
        self.assertIs(build_city_error_memory_rows, city_error_memory.build_city_error_memory_rows)

    def test_classify_error_pattern_prefers_false_upside(self):
        row = {
            "issued_forecast_max": 24.0,
            "actual_daymax": 21.0,
            "source_conflict_flags_at_issue": ["forecast_above_daymax_after_peak", "taf_conflict"],
        }

        self.assertEqual(classify_error_pattern(row), "false_upside_after_closeout")

    def test_city_error_memory_aggregates_top_pattern(self):
        rows = [
            {"icao": "EGLC", "issued_forecast_max": 18, "actual_daymax": 10, "source_conflict_flags_at_issue": ["wu_metar_divergence"]},
            {"icao": "EGLC", "issued_forecast_max": 17, "actual_daymax": 10, "source_conflict_flags_at_issue": ["taf_conflict"]},
            {"icao": "EGLC", "issued_forecast_max": 10, "actual_daymax": 10, "source_conflict_flags_at_issue": []},
        ]

        memory = build_city_error_memory_rows(rows)

        self.assertEqual(memory[0]["icao"], "EGLC")
        self.assertEqual(memory[0]["top_error_pattern"], "source_mismatch")
        self.assertIn("settlement-station proof", memory[0]["corrective_hint"])

    def test_source_speed_profile_buckets_latency(self):
        self.assertEqual(classify_source_speed_profile(5.0, 0.0), "fast_primary")
        self.assertEqual(classify_source_speed_profile(5.0, 0.5), "noisy_fast")
        self.assertEqual(classify_source_speed_profile(25.0, 0.0), "stable_but_late")
        self.assertEqual(classify_source_speed_profile(70.0, 0.0), "stale_risk")

    def test_build_source_latency_rows_includes_polymarket_lag(self):
        source_rows = [
            {
                "icao": "LLBG",
                "issued_at_utc": "2026-04-26T10:00:00+00:00",
                "metar_age_at_issue": 8,
                "source_qc_snapshot": {"model_cycle_age_min": 2},
            }
        ]
        signals = {
            "generated_at_utc": "2026-04-26T10:10:00Z",
            "cities": [{"icao": "LLBG", "odds_updated_at": "2026-04-26T10:00:00+00:00"}],
        }

        rows = build_source_latency_rows(source_rows, signals)
        names = {row["source_name"] for row in rows}

        self.assertIn("metar", names)
        self.assertIn("model_cycle", names)
        self.assertIn("polymarket_odds", names)

    def test_card_truth_qa_flags_overconfident_blocked_city(self):
        signals = {
            "cities": [
                {
                    "icao": "EGLC",
                    "confidence": 72,
                    "settlement_truth_check": "blocked",
                    "temperature_truth_contract_status": "source_mismatch",
                    "model_agreement": "notable_divergence",
                    "odds_status": "live_quotes",
                }
            ]
        }

        rows = build_card_truth_qa_rows(signals)
        flags = {row["qa_flag"] for row in rows}

        self.assertIn("blocked_truth_not_cautious_enough", flags)
        self.assertIn("truth_contract_conflict_vs_confidence", flags)
        self.assertIn("model_divergence_confidence_risk", flags)

    def test_city_trust_label_respects_gates(self):
        self.assertEqual(city_trust_label({"settlement_truth_check": "fail", "confidence": 90}), "gated")
        self.assertEqual(city_trust_label({"settlement_truth_check": "watch", "confidence": 90}), "watch")
        self.assertEqual(
            city_trust_label(
                {
                    "settlement_truth_check": "pass",
                    "odds_status": "live_quotes",
                    "confidence": 70,
                }
            ),
            "ready_observe",
        )

    def test_operator_brief_mentions_evidence_stage(self):
        brief = render_operator_morning_brief(
            generated_at_utc="2026-04-26T10:00:00Z",
            city_trust_rows=[{"current_trust_label": "ready_observe"}],
            city_error_rows=[],
            speed_profile_rows=[],
            card_qa_rows=[],
            edge_rows=[],
            anomaly_rows=[],
            walkforward_score_rows=[{"segment": "all", "blend_gain_vs_runtime_forecast_mae_c": "-0.08"}],
        )

        self.assertIn("evidence-building", brief)
        self.assertIn("live max", brief)


if __name__ == "__main__":
    unittest.main()
