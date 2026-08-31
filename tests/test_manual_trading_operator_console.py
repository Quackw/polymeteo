import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from monitoring.project_manual_trading_operator_console import (
    NO_EXECUTION_MODE,
    OPERATOR_SHADOW_TRADES_PATH,
    build_manual_operator_console_outputs,
    build_manual_operator_console_rows,
    log_operator_shadow_trade,
)


def _write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _append_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


class ManualTradingOperatorConsoleTests(unittest.TestCase):
    def _fixture(self, root: Path, *, data_ready=True):
        _write_csv(
            root / "reports/trading_readiness/01_preview_gate_blockers.csv",
            [
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "preview_status": "blocked",
                    "requested_mode": "shadow",
                    "allowed_mode": "shadow",
                    "pressure_class": "shadow_only_policy",
                    "blocking_gates": "shadow_only_policy",
                    "classification": "POLICY_REVIEW_CANDIDATE",
                    "manual_watch_bucket": "MANUAL_WATCH_OBSERVE_ONLY",
                    "recommended_action": "add to manual watch board only",
                    "rationale": "truth path ready but policy gate remains",
                },
                {
                    "icao": "EGLC",
                    "city": "London",
                    "preview_status": "blocked",
                    "requested_mode": "canary",
                    "allowed_mode": "shadow",
                    "pressure_class": "promotion_or_evidence",
                    "blocking_gates": "promotion_ceiling; confidence_gate",
                    "classification": "WATCH_ONLY_CANDIDATE",
                    "manual_watch_bucket": "MANUAL_WATCH_OBSERVE_ONLY",
                    "recommended_action": "add to manual watch board only",
                    "rationale": "closest canary but still blocked",
                },
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "preview_status": "blocked",
                    "requested_mode": "shadow",
                    "allowed_mode": "shadow",
                    "pressure_class": "shadow_only_policy",
                    "blocking_gates": "shadow_only_policy",
                    "classification": "REAL_BLOCK",
                    "manual_watch_bucket": "DIAGNOSTIC_WATCH_ONLY",
                    "recommended_action": "fix alert timing",
                    "rationale": "alert timing not ready",
                },
            ],
        )
        _write_csv(
            root / "reports/analysis/trading_console_city_matrix.csv",
            [
                {"icao": "UUWW", "city": "Moscow", "trading_actionability": "watch_only", "console_bucket": "best_candidates_now", "support_noise": "watch"},
                {"icao": "EGLC", "city": "London", "trading_actionability": "blocked", "console_bucket": "blocked_cities", "support_noise": "watch"},
                {"icao": "LLBG", "city": "Tel Aviv", "trading_actionability": "watch_only", "console_bucket": "promotion_candidates", "support_noise": "watch"},
            ],
        )
        _write_csv(
            root / "reports/analysis/active_trading_truth_alignment.csv",
            [
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "current_truth_status": "market_confirmed",
                    "settlement_verification_state": "verified_direct",
                    "alert_timing_severity": "low",
                    "alert_timing_verdict": "confirm_on_time",
                    "operator_next_action": "policy_unblock_review",
                    "unblock_candidate": "True",
                },
                {
                    "icao": "EGLC",
                    "city": "London",
                    "current_truth_status": "display_only",
                    "settlement_verification_state": "needs_verification",
                    "alert_timing_severity": "high",
                    "alert_timing_verdict": "confirmed_alert_missing",
                },
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "current_truth_status": "market_confirmed",
                    "settlement_verification_state": "verified_direct",
                    "alert_timing_severity": "high",
                    "alert_timing_verdict": "no_prealert_gap",
                    "operator_next_action": "fix_alert_timing",
                },
            ],
        )
        _write_json(
            root / "runtime/data_continuity_guard.json",
            {
                "overall_status": "HEALTHY" if data_ready else "WATCH",
                "live_data_safe": True,
                "manual_trading_data_ready": data_ready,
                "consumer_migration_ready": data_ready,
            },
        )
        _append_jsonl(
            root / "data/alignment_metrics_hourly.jsonl",
            [
                {
                    "station": "UUWW",
                    "primary_forecast": 1.0,
                    "consensus_forecast": 1.2,
                    "forecast_delta_abs": 0.2,
                    "agreement_bucket": "strong_agreement",
                    "alignment_rate_24h": 1.0,
                }
            ],
        )
        _append_jsonl(
            root / "data/trading_decisions_log.jsonl",
            [
                {
                    "station": "UUWW",
                    "state": "PRIMARY_WITH_CONSENSUS_SUPPORT",
                    "forecast_source_candidate": "primary",
                    "rollout_gate_passed": False,
                    "reason_codes": ["tight_model_cluster"],
                }
            ],
        )

    def test_console_is_shadow_only_and_observe_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root)

            rows = build_manual_operator_console_rows(root)
            by_icao = {row["icao"]: row for row in rows}

            self.assertEqual(by_icao["UUWW"]["manual_watch_bucket"], "MANUAL_WATCH_OBSERVE_ONLY")
            self.assertEqual(by_icao["EGLC"]["manual_watch_bucket"], "MANUAL_WATCH_OBSERVE_ONLY")
            self.assertEqual(by_icao["LLBG"]["manual_watch_bucket"], "DIAGNOSTIC_WATCH_ONLY")
            self.assertEqual(by_icao["UUWW"]["risk_level"], "medium")
            self.assertEqual(by_icao["EGLC"]["risk_level"], "high")
            self.assertTrue(all(row["execution_mode"] == NO_EXECUTION_MODE for row in rows))
            self.assertTrue(all(row["execution_enabled"] is False for row in rows))
            self.assertTrue(all(row["manual_trade_review_eligible"] is False for row in rows))
            self.assertIn("tight_model_cluster", by_icao["UUWW"]["reason_codes"])

    def test_data_not_ready_blocks_manual_readiness_but_not_live_safety(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root, data_ready=False)

            rows = build_manual_operator_console_rows(root)

            self.assertTrue(all(row["live_data_safe"] is True for row in rows))
            self.assertTrue(all(row["manual_trading_data_ready"] is False for row in rows))
            self.assertTrue(all(row["risk_level"] == "data_blocked" for row in rows))
            self.assertTrue(all(row["execution_enabled"] is False for row in rows))

    def test_outputs_write_console_state_and_log(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root)

            outputs = build_manual_operator_console_outputs(root)

            self.assertTrue(Path(outputs["markdown_path"]).exists())
            self.assertTrue(Path(outputs["csv_path"]).exists())
            self.assertTrue(Path(outputs["state_path"]).exists())
            self.assertTrue(Path(outputs["log_path"]).exists())
            state = json.loads(Path(outputs["state_path"]).read_text(encoding="utf-8"))
            self.assertFalse(state["execution_enabled"])
            self.assertEqual(state["execution_mode"], NO_EXECUTION_MODE)
            self.assertCountEqual(state["manual_watch_icaos"], ["EGLC", "UUWW"])

    def test_operator_shadow_trade_log_is_shadow_only_jsonl(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            payload = log_operator_shadow_trade(
                icao="llbg",
                bias="support_upper_tail",
                entry_temp=None,
                day_max_at_entry=29.1,
                bot_target=30.0,
                market_strike=30.0,
                target_local_date="2026-05-01",
                source_quality_grade="c",
                button_pressed_at_utc=datetime(2026, 5, 5, 6, 0, tzinfo=timezone.utc),
                button_pressed_at_local="2026-05-05T09:00:00+03:00",
                station_timezone="Asia/Jerusalem",
                station_utc_offset_hours=3,
                market_price_at_press=0.37,
                market_yes_price_at_press=0.37,
                market_no_price_at_press=0.63,
                market_contract_label_at_press="30°C",
                odds_updated_at_utc="2026-05-05T05:59:00+00:00",
                operator_id="operator-1",
                repo_root=root,
            )

            path = root / OPERATOR_SHADOW_TRADES_PATH
            self.assertTrue(path.exists())
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0], payload)
            self.assertEqual(payload["execution_mode"], NO_EXECUTION_MODE)
            self.assertFalse(payload["execution_enabled"])
            self.assertEqual(payload["icao"], "LLBG")
            self.assertEqual(payload["action"], "BUY")
            self.assertEqual(payload["market_side"], "YES")
            self.assertEqual(payload["market_kind"], "tmax")
            self.assertEqual(payload["bias"], "support_upper_tail")
            self.assertEqual(payload["bot_bias"], "support_upper_tail")
            self.assertIsNone(payload["entry_temp"])
            self.assertEqual(payload["day_max_at_entry"], 29.1)
            self.assertEqual(payload["bot_target"], 30.0)
            self.assertEqual(payload["market_strike"], 30.0)
            self.assertEqual(payload["target_local_date"], "2026-05-01")
            self.assertEqual(payload["source_quality_grade"], "C")
            self.assertEqual(payload["timestamp_utc"], "2026-05-05T06:00:00+00:00")
            self.assertEqual(payload["button_pressed_at_utc"], "2026-05-05T06:00:00+00:00")
            self.assertEqual(payload["button_pressed_at_local"], "2026-05-05T09:00:00+03:00")
            self.assertEqual(payload["station_timezone"], "Asia/Jerusalem")
            self.assertEqual(payload["station_utc_offset_hours"], 3.0)
            self.assertEqual(payload["market_price_at_press"], 0.37)
            self.assertEqual(payload["market_yes_price_at_press"], 0.37)
            self.assertEqual(payload["market_no_price_at_press"], 0.63)
            self.assertEqual(payload["market_contract_label_at_press"], "30°C")
            self.assertEqual(payload["odds_updated_at_utc"], "2026-05-05T05:59:00+00:00")


if __name__ == "__main__":
    unittest.main()
