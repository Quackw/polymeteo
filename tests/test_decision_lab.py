import tempfile
import unittest
from pathlib import Path

from analysis.decision_lab import build_decision_lab_outputs


class DecisionLabTests(unittest.TestCase):
    def test_build_decision_lab_outputs_collects_actionable_items(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)

            (analysis_dir / "source_health_table.csv").write_text(
                "source,health,status,current_mode,last_success_at,last_error,last_detail\n"
                "metar_pipeline,degraded,aging,noaa_primary,2026-04-22T11:30:00Z,,fallback\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,ops_tag,timing_status,latest_market_verdict\n"
                "UUWW,Moscow,red,no-trade,unstable,market-led move\n",
                encoding="utf-8",
            )
            (analysis_dir / "signal_quality_ranking.csv").write_text(
                "rank,signal_family,trade_utility_score,edge_false_alarm_rate,edge_brier_skill,sample_size\n"
                "1,model_delta,-0.200,0.700,-0.500,12\n",
                encoding="utf-8",
            )
            (analysis_dir / "market_edge_city_regime_matrix.csv").write_text(
                "icao,signal_led_days,market_led_days,five_minute_reprice_windows\n"
                "UUWW,1,4,11\n",
                encoding="utf-8",
            )
            (analysis_dir / "shadow_metrics.csv").write_text(
                "challenger_model,icao,regime,sample_days,mean_advantage_c,coverage_ratio_total,shadow_verdict\n"
                "ECMWF AIFS Single,UUWW,cold_morning,4,0.800,1.0,challenger_better\n",
                encoding="utf-8",
            )

            outputs = build_decision_lab_outputs(repo_root)
            output_text = Path(outputs["decision_lab_output_path"]).read_text(encoding="utf-8")
            report_text = Path(outputs["decision_lab_report_path"]).read_text(encoding="utf-8")

            self.assertIn("data:metar_pipeline", output_text)
            self.assertIn("signal:model_delta", output_text)
            self.assertIn("model:ECMWF AIFS Single:UUWW:cold_morning", output_text)
            self.assertIn("Agent Tasks", report_text)

    def test_decision_lab_skips_healthy_standby_sources_and_merges_policy_scope_cleanly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)

            (analysis_dir / "source_health_table.csv").write_text(
                "source,health,status,current_mode,last_success_at,last_error,last_detail\n"
                "metar_avwx,healthy,standby,standby,2026-04-22T11:30:00Z,,fallback\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,ops_tag,timing_status,latest_market_verdict\n"
                "LTFM,Istanbul,red,no-trade,caution,signal-led move\n",
                encoding="utf-8",
            )
            (analysis_dir / "signal_quality_ranking.csv").write_text(
                "rank,signal_family,trade_utility_score,edge_false_alarm_rate,edge_brier_skill,sample_size\n",
                encoding="utf-8",
            )
            (analysis_dir / "market_edge_city_regime_matrix.csv").write_text(
                "icao,signal_led_days,market_led_days,five_minute_reprice_windows\n"
                "LTFM,1,4,12\n",
                encoding="utf-8",
            )
            (analysis_dir / "shadow_metrics.csv").write_text(
                "challenger_model,icao,regime,sample_days,mean_advantage_c,coverage_ratio_total,shadow_verdict\n",
                encoding="utf-8",
            )

            outputs = build_decision_lab_outputs(repo_root)
            output_text = Path(outputs["decision_lab_output_path"]).read_text(encoding="utf-8")
            report_text = Path(outputs["decision_lab_report_path"]).read_text(encoding="utf-8")

            self.assertNotIn("data:metar_avwx", output_text)
            self.assertIn("policy:LTFM", output_text)
            self.assertIn(
                "Не ослаблять guardrails по `LTFM`: город остаётся проблемным для actionability, а рынок слишком часто быстрее сигнала.",
                report_text,
            )
            self.assertIn("рынок слишком часто быстрее сигнала", report_text)


if __name__ == "__main__":
    unittest.main()
