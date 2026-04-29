from __future__ import annotations

import csv
import py_compile
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis import project_network_readiness_repair_v3 as repair_v3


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


def _make_fixture(root: Path) -> None:
    analysis = root / "reports/analysis"
    analysis.mkdir(parents=True, exist_ok=True)

    (root / "data/raw/iem_metar").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/iem_metar/ltfm_iem_2023_2026.csv").write_text(
        "Too many requests from your IP address, slow down.",
        encoding="utf-8",
    )

    _write_csv(
        analysis / "moscow_hourly_archive.csv",
        [
            {"timestamp_utc": "2023-01-01T00:00:00Z", "temperature_c": "0"},
            {"timestamp_utc": "2023-01-01T01:00:00Z", "temperature_c": "1"},
        ],
        ["timestamp_utc", "temperature_c"],
    )
    _write_csv(
        root / "data/moscow/raw/uuee_iem_asos_2023_2026.csv",
        [
            {"station": "UUEE", "valid": "2023-01-01 00:00", "tmpc": "0.2", "dwpc": "0", "mslp": "", "sknt": "1", "drct": "0", "vsby": "10", "skyc1": "CLR", "metar": ""},
            {"station": "UUEE", "valid": "2023-01-01 01:00", "tmpc": "1.1", "dwpc": "0", "mslp": "", "sknt": "1", "drct": "0", "vsby": "10", "skyc1": "CLR", "metar": ""},
            {"station": "UUEE", "valid": "2023-01-01 02:00", "tmpc": "1.2", "dwpc": "0", "mslp": "", "sknt": "1", "drct": "0", "vsby": "10", "skyc1": "CLR", "metar": ""},
        ],
        ["station", "valid", "tmpc", "dwpc", "mslp", "sknt", "drct", "vsby", "skyc1", "metar"],
    )
    _write_csv(
        root / "data/moscow/raw/uudd_iem_asos_2023_2026.csv",
        [
            {"station": "UUDD", "valid": "2023-01-01 00:00", "tmpc": "5", "dwpc": "0", "mslp": "", "sknt": "1", "drct": "0", "vsby": "10", "skyc1": "CLR", "metar": ""},
        ],
        ["station", "valid", "tmpc", "dwpc", "mslp", "sknt", "drct", "vsby", "skyc1", "metar"],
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
            {"date": "2026-04-23", "bucket": "6", "usable_for_bias": "yes", "night_start_yes_price": "0.2", "won": "yes"},
            {"date": "2026-04-24", "bucket": "7", "usable_for_bias": "yes", "night_start_yes_price": "0.2", "won": "yes"},
            {"date": "2026-04-25", "bucket": "5", "usable_for_bias": "yes", "night_start_yes_price": "0.2", "won": "yes"},
        ],
        ["date", "bucket", "usable_for_bias", "night_start_yes_price", "won"],
    )
    (analysis / "paris_dual_readiness_passport.md").write_text("# Paris Dual Readiness Passport\n", encoding="utf-8")

    _write_csv(
        analysis / "london_settlement_crosscheck.csv",
        [
            {"local_date": "2026-04-22", "archive_raw_bucket": "18", "wu_bucket": "18", "runtime_actual_daymax_c": "10", "wu_minus_archive_c": "0", "verdict": "archive_matches_wu"},
        ],
        ["local_date", "archive_raw_bucket", "wu_bucket", "runtime_actual_daymax_c", "wu_minus_archive_c", "verdict"],
    )
    _write_csv(
        analysis / "london_truth_path_cases.csv",
        [
            {"local_date": "2026-04-22", "classification": "runtime_closeout_used_reset_day_max"},
        ],
        ["local_date", "classification"],
    )
    _write_csv(
        root / "data/london/raw/egll_iem_asos_2026.csv",
        [
            {"station": "EGLL", "valid": "2026-04-22 12:00", "tmpc": "18"},
        ],
        ["station", "valid", "tmpc"],
    )

    _write_csv(
        analysis / "network_city_readiness_matrix.csv",
        [
            {"city_key": "LLBG", "city": "Tel Aviv", "trading_readiness": "paper-trading-ready", "blockers": "live_truth_boundary_no_use"}
        ],
        ["city_key", "city", "trading_readiness", "blockers"],
    )


def _write_valid_ltfm_fixture(root: Path) -> None:
    rows: list[dict[str, object]] = []
    end = datetime.utcnow().replace(minute=0, second=0, microsecond=0)
    stamp = end - timedelta(days=731)
    while stamp <= end:
        rows.append(
            {
                "station": "LTFM",
                "valid": stamp.strftime("%Y-%m-%d %H:%M"),
                "tmpc": "12",
                "dwpc": "8",
                "mslp": "1015",
                "sknt": "4",
                "drct": "90",
                "vsby": "10",
                "skyc1": "CLR",
                "skyc2": "",
                "skyc3": "",
                "metar": "LTFM TEST",
            }
        )
        stamp += timedelta(hours=1)
    _write_csv(
        root / "data/raw/iem_metar/ltfm_iem_2023_2026.csv",
        rows,
        ["station", "valid", "tmpc", "dwpc", "mslp", "sknt", "drct", "vsby", "skyc1", "skyc2", "skyc3", "metar"],
    )


class NetworkReadinessRepairV3Tests(unittest.TestCase):
    def _run(self) -> Path:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        root = Path(tempdir.name)
        _make_fixture(root)
        repair_v3.run_network_readiness_repair_v3(root)
        return root

    def test_istanbul_rate_limit_does_not_create_fake_archive(self) -> None:
        root = self._run()
        rows = _read_csv(root / "reports/analysis/istanbul_hourly_archive.csv")
        readiness = (root / "reports/analysis/istanbul_archive_readiness.md").read_text(encoding="utf-8")
        self.assertEqual(rows, [])
        self.assertIn("source_unavailable", readiness)

    def test_istanbul_valid_archive_updates_standard_matrix(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        root = Path(tempdir.name)
        _make_fixture(root)
        _write_valid_ltfm_fixture(root)
        repair_v3.run_network_readiness_repair_v3(root)
        matrix = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")}
        self.assertEqual(matrix["LTFM"]["archive_status"], "ready")
        self.assertEqual(matrix["LTFM"]["trading_readiness"], "archive-ready")
        self.assertNotEqual(matrix["LTFM"]["coverage"], "0.000")

    def test_moscow_backfill_is_marked_shadow_and_backfill(self) -> None:
        root = self._run()
        rows = _read_csv(root / "reports/analysis/moscow_backfilled_archive_shadow.csv")
        self.assertTrue(rows)
        self.assertTrue(all(row["source"] == "backfill" for row in rows))
        self.assertTrue(all(row["backfill_source"] for row in rows))

    def test_paris_tmin_remains_pilot_without_both_gates(self) -> None:
        root = self._run()
        ladder = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_trading_readiness_ladder.csv")}
        self.assertEqual(ladder["LFPB Tmin"]["readiness_level"], "trading-pilot")

    def test_ankara_not_promoted_without_settlement_sample(self) -> None:
        root = self._run()
        matrix = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")}
        self.assertEqual(matrix["LTAC"]["trading_readiness"], "paper-trading-ready")

    def test_london_gate_is_watch_not_trading_pilot(self) -> None:
        root = self._run()
        decision = (root / "reports/analysis/london_trading_gate_decision.md").read_text(encoding="utf-8")
        matrix = {row["city_key"]: row for row in _read_csv(root / "reports/analysis/network_city_readiness_matrix.csv")}
        self.assertIn("WATCH", decision)
        self.assertEqual(matrix["EGLC"]["trading_readiness"], "archive-ready")

    def test_v3_guardrails_pass_and_production_hash_check_exists(self) -> None:
        root = self._run()
        guardrails = _read_csv(root / "reports/analysis/network_repair_v3_guardrails.csv")
        self.assertTrue(guardrails)
        self.assertTrue(all(row["status"] == "PASS" for row in guardrails))
        self.assertIn("production guard hashes unchanged", {row["check"] for row in guardrails})

    def test_module_py_compile_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            py_compile.compile(
                str(Path(__file__).resolve().parents[1] / "analysis" / "project_network_readiness_repair_v3.py"),
                cfile=str(Path(tmp_dir) / "project_network_readiness_repair_v3.pyc"),
                doraise=True,
            )


if __name__ == "__main__":
    unittest.main()
