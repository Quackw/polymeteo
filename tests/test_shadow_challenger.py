import tempfile
import unittest
from pathlib import Path

from analysis.project_shadow_challenger import build_shadow_challenger_outputs


class ShadowChallengerTests(unittest.TestCase):
    def test_build_shadow_challenger_outputs_generates_metrics_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)

            (analysis_dir / "ecmwf_aifs_single_comparison.csv").write_text(
                "actual_daymax_c,aifs_single_error_c,city,icao,internal_error_c,lead_hours_mean,local_date,regime\n"
                "20,-0.5,Moscow,UUWW,1.2,8,2026-04-20,cold_morning\n"
                "21,-0.3,Moscow,UUWW,0.8,7,2026-04-21,cold_morning\n",
                encoding="utf-8",
            )
            (analysis_dir / "ecmwf_aifs_ens_comparison.csv").write_text(
                "actual_daymax_c,aifs_ens_error_c,aifs_ens_spread_c,city,coverage_state,expected_member_count,icao,internal_error_c,lead_hours_mean,local_date,regime,sampled_member_count\n"
                "20,-1.1,1.8,Moscow,partial,51,UUWW,0.6,5,2026-04-20,cold_morning,10\n"
                "21,-0.9,1.6,Moscow,partial,51,UUWW,0.7,4,2026-04-21,cold_morning,12\n",
                encoding="utf-8",
            )

            outputs = build_shadow_challenger_outputs(repo_root)
            metrics_text = Path(outputs["shadow_metrics_path"]).read_text(encoding="utf-8")
            report_text = Path(outputs["shadow_evaluation_report_path"]).read_text(encoding="utf-8")

            self.assertIn("ECMWF AIFS Single", metrics_text)
            self.assertIn("ECMWF AIFS ENS", metrics_text)
            self.assertIn("Shadow evaluation report", report_text)


if __name__ == "__main__":
    unittest.main()
