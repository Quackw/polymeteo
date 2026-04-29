from __future__ import annotations

import csv
import json
import py_compile
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis import project_network_readiness_completion as completion


def _write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _make_fixture(root: Path, *, london_reset: bool = True) -> None:
    analysis = root / "reports/analysis"
    coverage = root / "reports/coverage"
    analysis.mkdir(parents=True, exist_ok=True)
    coverage.mkdir(parents=True, exist_ok=True)

    _write_csv(
        coverage / "ltac_obs_yearly.csv",
        [
            {"scope": "obs_year", "period_key": "2023", "checkpoint_local": "ALL", "group_name": "temperature", "rows": 10, "completeness": 1.0, "status": "valid"},
            {"scope": "obs_year", "period_key": "2024", "checkpoint_local": "ALL", "group_name": "temperature", "rows": 10, "completeness": 1.0, "status": "valid"},
        ],
        ["scope", "period_key", "checkpoint_local", "group_name", "rows", "completeness", "status"],
    )
    (analysis / "ltac_forecast_calibration_report.md").write_text("LTAC calibration exists\n", encoding="utf-8")

    _write_csv(
        analysis / "moscow_hourly_archive.csv",
        [
            {"timestamp_utc": "2023-01-01T00:00:00Z", "temperature_c": "-2"},
            {"timestamp_utc": "2023-01-15T00:00:00Z", "temperature_c": "-1"},
        ],
        ["timestamp_utc", "temperature_c"],
    )
    (analysis / "moscow_shadow_calibration_summary.md").write_text("calibrated\n", encoding="utf-8")
    (analysis / "moscow_seasonal_calibration.md").write_text("seasonal\n", encoding="utf-8")

    _write_csv(
        analysis / "london_hourly_archive.csv",
        [
            {"timestamp_utc": "2023-01-01T00:00:00Z", "temperature_c": "10"},
            {"timestamp_utc": "2026-04-24T00:00:00Z", "temperature_c": "12"},
        ],
        ["timestamp_utc", "temperature_c"],
    )
    _write_csv(
        analysis / "london_settlement_crosscheck.csv",
        [
            {
                "local_date": "2026-04-22",
                "archive_raw_max_c": "18",
                "wu_bucket": "18",
                "wu_summary_max_c": "18",
                "runtime_actual_daymax_c": "10",
                "wu_minus_archive_c": "0",
                "verdict": "archive_matches_wu",
            }
        ],
        ["local_date", "archive_raw_max_c", "wu_bucket", "wu_summary_max_c", "runtime_actual_daymax_c", "wu_minus_archive_c", "verdict"],
    )
    _write_csv(
        analysis / "london_truth_path_cases.csv",
        [
            {
                "local_date": "2026-04-22",
                "archive_raw_max_c": "18",
                "wu_summary_max_c": "18",
                "runtime_actual_daymax_c": "10",
                "wu_minus_archive_c": "0",
                "classification": "runtime_closeout_used_reset_day_max" if london_reset else "",
            }
        ],
        ["local_date", "archive_raw_max_c", "wu_summary_max_c", "runtime_actual_daymax_c", "wu_minus_archive_c", "classification"],
    )

    _write_csv(
        analysis / "paris_lfpb_hourly_archive_full.csv",
        [
            {"timestamp_utc": "2023-01-01T00:00:00Z", "temp_c": "5"},
            {"timestamp_utc": "2026-04-24T00:00:00Z", "temp_c": "8"},
        ],
        ["timestamp_utc", "temp_c"],
    )
    _write_csv(
        analysis / "paris_tmin_settlement_verification.csv",
        [
            {"date": "2026-04-23", "status": "closed_resolved_bucket", "match": "yes"},
            {"date": "2026-04-24", "status": "closed_resolved_bucket", "match": "yes"},
            {"date": "2026-04-25", "status": "closed_resolved_bucket", "match": "yes"},
        ],
        ["date", "status", "match"],
    )
    _write_csv(
        analysis / "paris_tmin_market_odds_history.csv",
        [
            {"date": "2026-04-23", "usable_for_bias": "yes"},
            {"date": "2026-04-24", "usable_for_bias": "yes"},
            {"date": "2026-04-25", "usable_for_bias": "yes"},
        ],
        ["date", "usable_for_bias"],
    )
    _write_csv(
        analysis / "paris_tmax_settlement_verification.csv",
        [
            {"date": "2026-04-15", "status": "closed_resolved_bucket", "match_lfpb": "no", "match_lfpg": "yes", "match_settlement_source": "yes"},
            {"date": "2026-04-16", "status": "closed_resolved_bucket", "match_lfpb": "yes", "match_lfpg": "yes", "match_settlement_source": "yes"},
        ],
        ["date", "status", "match_lfpb", "match_lfpg", "match_settlement_source"],
    )
    (analysis / "paris_tmax_bucket_mapping.md").write_text("bucket mapping\n", encoding="utf-8")

    (analysis / "llbg_rollout_decision.json").write_text(
        json.dumps(
            {
                "key_metrics": {
                    "archive_rows": 74777,
                    "hourly_bucket_completeness": 0.999,
                    "conflict_rate": 0.00004,
                    "current_runtime_forecast_mae_c": 0.286,
                    "settlement_overlap_days": 0,
                },
                "source_roles": {"analysis_backbone": {"score": 0.999}},
            }
        ),
        encoding="utf-8",
    )


class NetworkReadinessCompletionTests(unittest.TestCase):
    def _run_pack(self, *, london_reset: bool = True) -> Path:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        root = Path(tempdir.name)
        _make_fixture(root, london_reset=london_reset)
        completion.run_network_readiness_completion(root)
        return root

    def test_istanbul_archive_reports_source_unavailable_without_fake_rows(self) -> None:
        root = self._run_pack()
        rows = _read_csv(root / "reports/analysis/istanbul_hourly_archive.csv")
        summary = (root / "reports/analysis/istanbul_archive_quality_summary.md").read_text(encoding="utf-8")
        self.assertEqual(rows, [])
        self.assertIn("source_unavailable", summary)
        self.assertIn("No synthetic hourly rows", summary)

    def test_readiness_ladder_ordering_prevents_skip_level_promotion(self) -> None:
        base = dict(
            archive_years=3,
            hourly_coverage=0.99,
            sanity_passed=True,
            max_gap_days=0,
            settlement_unknown_without_hypothesis=False,
            source_quality_ok=True,
            runtime_consistency_ok=True,
            model_calibrated=True,
            seasonal_breakdown=True,
            bucket_mapping_ready=True,
        )
        self.assertEqual(completion.infer_readiness_level(**base, settlement_matches=0, clob_events=0), "paper-trading-ready")
        self.assertEqual(completion.infer_readiness_level(**base, settlement_matches=3, clob_events=0), "trading-pilot")
        self.assertEqual(completion.infer_readiness_level(**base, settlement_matches=7, clob_events=9), "trading-pilot")
        self.assertEqual(completion.infer_readiness_level(**base, settlement_matches=7, clob_events=10), "trading-ready")

    def test_ankara_passport_contains_exactly_one_final_status(self) -> None:
        root = self._run_pack()
        passport = (root / "reports/analysis/ankara_unified_readiness_passport.md").read_text(encoding="utf-8")
        self.assertEqual(passport.count("Final readiness status:"), 1)

    def test_moscow_long_gaps_remain_explicit_and_block_ready(self) -> None:
        root = self._run_pack()
        gap_report = (root / "reports/analysis/moscow_archive_gap_audit.md").read_text(encoding="utf-8")
        matrix = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")}
        self.assertIn("blocks READY", gap_report)
        self.assertLessEqual(completion._level_index(matrix["UUWW"]["trading_readiness"]), completion._level_index("archive-ready"))

    def test_london_gate_does_not_auto_promote_when_root_cause_insufficient(self) -> None:
        root = self._run_pack(london_reset=False)
        decision = (root / "reports/analysis/london_trading_gate_decision.md").read_text(encoding="utf-8")
        matrix = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")}
        self.assertIn("GATED_NO_USE", decision)
        self.assertLessEqual(completion._level_index(matrix["EGLC"]["trading_readiness"]), completion._level_index("support-ready"))

    def test_paris_tmin_cannot_be_trading_ready_without_required_evidence(self) -> None:
        root = self._run_pack()
        ladder = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_trading_readiness_ladder.csv")}
        self.assertNotEqual(ladder["LFPB Tmin"]["readiness_level"], "trading-ready")

    def test_paris_tmax_cannot_exceed_trading_pilot_without_three_matches(self) -> None:
        level = completion.infer_readiness_level(
            archive_years=3,
            hourly_coverage=0.99,
            sanity_passed=True,
            max_gap_days=0,
            settlement_unknown_without_hypothesis=False,
            source_quality_ok=True,
            runtime_consistency_ok=True,
            model_calibrated=True,
            seasonal_breakdown=True,
            settlement_matches=2,
            bucket_mapping_ready=True,
            clob_events=10,
        )
        self.assertEqual(level, "paper-trading-ready")

    def test_llbg_live_truth_boundary_remains_no_use(self) -> None:
        root = self._run_pack()
        status = (root / "reports/analysis/llbg_current_gate_status.md").read_text(encoding="utf-8")
        self.assertIn("Live runtime primary: `NO-USE`", status)

    def test_network_matrix_has_required_rows_and_status_cells(self) -> None:
        root = self._run_pack()
        matrix = _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")
        keys = {row["city_key"] for row in matrix}
        self.assertEqual(keys, {"LLBG", "LTFM", "UUWW", "LTAC", "EGLC", "LFPB"})
        self.assertTrue(all(row["archive_status"] and row["trading_readiness"] for row in matrix))

    def test_module_py_compile_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            py_compile.compile(
                str(Path(__file__).resolve().parents[1] / "analysis" / "project_network_readiness_completion.py"),
                cfile=str(Path(tmp_dir) / "project_network_readiness_completion.pyc"),
                doraise=True,
            )


if __name__ == "__main__":
    unittest.main()
