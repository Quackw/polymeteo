import csv
import json
import tempfile
import unittest
from pathlib import Path

from monitoring.project_shadow_watch_scoreboard import (
    MANUAL_WATCH_BUCKET,
    build_manual_watch_journal_rows,
    build_shadow_verification_scoreboard,
    build_shadow_watch_outputs,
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


class ShadowWatchScoreboardTests(unittest.TestCase):
    def _fixture(self, root: Path):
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
                "overall_status": "HEALTHY",
                "live_data_safe": True,
                "manual_trading_data_ready": True,
                "consumer_migration_ready": True,
            },
        )
        _append_jsonl(
            root / "data/consensus_shadow_verification.jsonl",
            [
                {
                    "timestamp_utc": "2026-04-29T09:00:00+00:00",
                    "station": "UUWW",
                    "local_date": "2026-04-29",
                    "state": "DIVERGENCE_MONITOR",
                    "forecast_delta_abs": 1.0,
                    "regime_mismatch": False,
                    "shadow_mode": True,
                    "rollout_gate_passed": False,
                    "metrics": {
                        "primary_forecast": 10.0,
                        "consensus_forecast": 9.0,
                        "agreement_bucket": "moderate_agreement",
                    },
                },
                {
                    "timestamp_utc": "2026-04-29T09:00:00+00:00",
                    "station": "EGLC",
                    "local_date": "2026-04-29",
                    "state": "PRIMARY_WITH_CONSENSUS_SUPPORT",
                    "forecast_delta_abs": 1.0,
                    "regime_mismatch": False,
                    "shadow_mode": True,
                    "rollout_gate_passed": False,
                    "metrics": {
                        "primary_forecast": 17.0,
                        "consensus_forecast": 18.0,
                        "agreement_bucket": "moderate_agreement",
                    },
                },
                {
                    "timestamp_utc": "2026-04-29T09:00:00+00:00",
                    "station": "LLBG",
                    "local_date": "2026-04-29",
                    "state": "PRIMARY_LOCK",
                    "forecast_delta_abs": 0.2,
                    "regime_mismatch": False,
                    "shadow_mode": True,
                    "rollout_gate_passed": False,
                    "metrics": {
                        "primary_forecast": 24.0,
                        "consensus_forecast": 24.2,
                        "agreement_bucket": "strong_agreement",
                    },
                },
            ],
        )
        _append_jsonl(
            root / "data/source_verification.jsonl",
            [
                {
                    "row_id": "live:2026-04-29:UUWW",
                    "icao": "UUWW",
                    "date_local": "2026-04-29",
                    "issued_at_utc": "2026-04-29T20:00:00+00:00",
                    "actual_daymax": 9.0,
                    "verification_quality_grade": "B",
                },
                {
                    "row_id": "live:2026-04-29:EGLC",
                    "icao": "EGLC",
                    "date_local": "2026-04-29",
                    "issued_at_utc": "2026-04-29T20:00:00+00:00",
                    "actual_daymax": 17.0,
                    "issued_forecast_max": 19.0,
                    "conflict_flags_at_issue": ["nowcast_conflict"],
                    "verification_quality_grade": "B",
                },
                {
                    "row_id": "live:2026-04-29:LLBG",
                    "icao": "LLBG",
                    "date_local": "2026-04-29",
                    "issued_at_utc": "2026-04-29T20:00:00+00:00",
                    "actual_daymax": 24.1,
                    "verification_quality_grade": "C",
                },
            ],
        )
        _append_jsonl(
            root / "data/dry_run_ledger.jsonl",
            [
                {
                    "timestamp": "2026-04-29T09:15:00+00:00",
                    "city": "UUWW",
                    "strike": 9.0,
                    "position": "YES",
                    "implied_prob": 0.4,
                    "bot_prob": 0.7,
                    "virtual_risk": 100,
                },
                {
                    "timestamp": "2026-04-29T09:20:00+00:00",
                    "city": "EGLC",
                    "strike": 18.0,
                    "position": "YES",
                    "implied_prob": 0.65,
                    "bot_prob": 0.8,
                    "virtual_risk": 100,
                },
            ],
        )

    def test_scoreboard_links_shadow_rows_to_truth_and_winners(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root)

            scoreboard = build_shadow_verification_scoreboard(root)
            detail_by_station = {row["station"]: row for row in scoreboard["detail_rows"]}
            summary_by_station = {row["station"]: row for row in scoreboard["summary_rows"]}

            self.assertEqual(detail_by_station["UUWW"]["winner"], "consensus")
            self.assertEqual(detail_by_station["UUWW"]["primary_abs_error"], 1.0)
            self.assertEqual(detail_by_station["UUWW"]["consensus_abs_error"], 0.0)
            self.assertEqual(summary_by_station["UUWW"]["consensus_mae"], 0.0)
            self.assertEqual(summary_by_station["UUWW"]["primary_mae"], 1.0)
            self.assertEqual(summary_by_station["EGLC"]["manual_watch_bucket"], MANUAL_WATCH_BUCKET)
            self.assertEqual(summary_by_station["LLBG"]["manual_watch_bucket"], "DIAGNOSTIC_WATCH_ONLY")

    def test_manual_watch_journal_only_contains_observe_only_candidates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root)

            scoreboard = build_shadow_verification_scoreboard(root)
            journal_rows = build_manual_watch_journal_rows(scoreboard["summary_rows"])
            stations = {row["station"] for row in journal_rows}

            self.assertEqual(stations, {"EGLC", "UUWW"})
            self.assertTrue(all(row["execution_enabled"] is False for row in journal_rows))
            self.assertTrue(all(row["manual_trade_review_eligible"] is False for row in journal_rows))
            self.assertTrue(all(row["watch_verdict"].endswith("no_trade") for row in journal_rows))

    def test_outputs_write_scoreboard_journal_and_state(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._fixture(root)

            outputs = build_shadow_watch_outputs(root)

            self.assertTrue(Path(outputs["scoreboard_rows_csv_path"]).exists())
            self.assertTrue(Path(outputs["scoreboard_summary_csv_path"]).exists())
            self.assertTrue(Path(outputs["manual_watch_journal_csv_path"]).exists())
            self.assertTrue(Path(outputs["manual_watch_journal_log_path"]).exists())
            self.assertTrue(Path(outputs["learning_journal_csv_path"]).exists())
            self.assertTrue(Path(outputs["learning_journal_markdown_path"]).exists())
            self.assertEqual(outputs["learning_state"]["settled_rows"], 2)
            self.assertEqual(outputs["learning_state"]["bot_right"], 1)
            self.assertEqual(outputs["learning_state"]["operator_lesson_candidates"], 1)
            self.assertEqual(outputs["state"]["station_count"], 3)
            self.assertEqual(outputs["state"]["manual_watch_count"], 2)
            self.assertFalse(outputs["state"]["execution_enabled"])


if __name__ == "__main__":
    unittest.main()
