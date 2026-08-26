import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_settlement_intelligence import (  # noqa: E402
    build_settlement_intelligence_outputs,
    evaluate_city_settlement_profile,
)


def _base_evidence():
    return {
        "settlement": {},
        "nightly": {},
        "source_reliability": {},
        "promotion": {},
        "operator": {},
        "temperature": {},
        "closeout": {},
        "backtest": {},
    }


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


class SettlementIntelligenceTests(unittest.TestCase):
    def test_active_divergence_marks_city_mismatch_prone(self):
        evidence = _base_evidence()
        evidence["settlement"]["RJTT"] = {
            "icao": "RJTT",
            "city": "Tokyo",
            "resolution_mode": "wu_daily_history_finalized",
            "source_divergence_status": "settlement_above_proxy",
            "proxy_max_c": "15.0",
            "market_reference_max_c": "19.0",
            "settlement_source_max_c": "19.0",
        }
        evidence["nightly"]["RJTT"] = {
            "icao": "RJTT",
            "current_source_state": "mismatch_detected",
            "divergence_severity": "critical",
        }
        evidence["source_reliability"]["RJTT"] = {
            "icao": "RJTT",
            "evidence_status": "verified",
            "usable_verified_sample_size": "8",
            "false_upside_after_closeout_rate": "0.125",
        }

        row = evaluate_city_settlement_profile("RJTT", evidence=evidence)

        self.assertEqual(row["settlement_profile"], "mismatch-prone city")
        self.assertEqual(row["mismatch_frequency"], "active_mismatch")
        self.assertEqual(row["conflict_severity"], "critical")
        self.assertIn("gate market use", row["next_action"])

    def test_direct_verified_city_can_be_stable(self):
        evidence = _base_evidence()
        evidence["settlement"]["UUWW"] = {
            "icao": "UUWW",
            "city": "Moscow",
            "resolution_mode": "direct_observation",
            "source_divergence_status": "aligned",
            "truth_status": "market_confirmed",
            "settlement_source_status": "verified_direct",
        }
        evidence["source_reliability"]["UUWW"] = {
            "icao": "UUWW",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "reliability_bucket": "high",
            "reliability_score": "0.8",
            "false_upside_after_closeout_rate": "0",
        }
        evidence["promotion"]["UUWW"] = {"icao": "UUWW", "settlement_maturity": "pass", "backtest_maturity": "pass"}

        row = evaluate_city_settlement_profile("UUWW", evidence=evidence)

        self.assertEqual(row["settlement_profile"], "stable settlement city")
        self.assertEqual(row["direct_verification_maturity"], "direct-primary-ready")
        self.assertEqual(row["conflict_severity"], "low")

    def test_direct_city_false_upside_does_not_create_settlement_mismatch(self):
        evidence = _base_evidence()
        evidence["settlement"]["LTFM"] = {
            "icao": "LTFM",
            "city": "Istanbul",
            "resolution_mode": "direct_observation",
            "source_divergence_status": "aligned",
            "settlement_source_status": "verified_direct",
        }
        evidence["source_reliability"]["LTFM"] = {
            "icao": "LTFM",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "false_upside_after_closeout_rate": "0.50",
        }
        evidence["promotion"]["LTFM"] = {"icao": "LTFM", "settlement_maturity": "pass", "backtest_maturity": "watch"}

        row = evaluate_city_settlement_profile("LTFM", evidence=evidence)

        self.assertEqual(row["mismatch_frequency"], "none_seen")
        self.assertNotEqual(row["settlement_profile"], "mismatch-prone city")

    def test_open_day_wu_without_mismatch_stays_support_only(self):
        evidence = _base_evidence()
        evidence["settlement"]["ZSPD"] = {
            "icao": "ZSPD",
            "city": "Shanghai",
            "resolution_mode": "wu_daily_history_finalized",
            "source_divergence_status": "aligned",
            "settlement_source_status": "wu_source_open_day",
            "settlement_source_finalized": "False",
        }
        evidence["source_reliability"]["ZSPD"] = {
            "icao": "ZSPD",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "reliability_bucket": "medium",
            "reliability_score": "0.7",
            "false_upside_after_closeout_rate": "0",
        }
        evidence["promotion"]["ZSPD"] = {"icao": "ZSPD", "verification_strength": "pass"}

        row = evaluate_city_settlement_profile("ZSPD", evidence=evidence)

        self.assertEqual(row["settlement_profile"], "open-day support city")
        self.assertEqual(row["wu_settlement_reliance"], "high")
        self.assertIn("open-day support only", row["next_action"])

    def test_missing_verification_is_weak_even_without_mismatch(self):
        evidence = _base_evidence()
        evidence["settlement"]["LTAC"] = {
            "icao": "LTAC",
            "city": "Ankara",
            "resolution_mode": "wu_daily_history_finalized",
            "source_divergence_status": "aligned",
            "settlement_source_finalized": "True",
        }

        row = evaluate_city_settlement_profile("LTAC", evidence=evidence)

        self.assertEqual(row["settlement_profile"], "verification-weak city")
        self.assertEqual(row["direct_verification_maturity"], "weak-or-missing")

    def test_outputs_write_all_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/settlement_alignment.csv",
                [{"icao": "LLBG", "city": "Tel Aviv", "resolution_mode": "direct_observation", "source_divergence_status": "aligned"}],
            )
            outputs = build_settlement_intelligence_outputs(root)

            self.assertTrue(Path(outputs["map_path"]).exists())
            self.assertTrue(Path(outputs["profile_csv_path"]).exists())
            self.assertTrue(Path(outputs["registry_path"]).exists())
            self.assertTrue(Path(outputs["risk_buckets_path"]).exists())


if __name__ == "__main__":
    unittest.main()
