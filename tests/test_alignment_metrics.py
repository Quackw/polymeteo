import math
import tempfile
import unittest
from pathlib import Path

from monitoring.alignment_metrics import AlignmentMonitor


class AlignmentMetricsTests(unittest.TestCase):
    def test_perfect_alignment(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": 20.0, "confidence": 80, "regime": "standard"},
            {"consensus_max": 20.1, "consensus_confidence": 82, "consensus_regime": "standard", "consensus_spread": 0.4},
            station="EGLC",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertEqual(metrics.agreement_bucket, "strong_agreement")
        self.assertFalse(metrics.divergence_detected)
        self.assertFalse(metrics.regime_mismatch)
        self.assertGreater(metrics.consensus_quality_score, 80)

    def test_moderate_divergence(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": 20.0, "confidence": 70},
            {"consensus_max": 21.2, "consensus_confidence": 68, "consensus_spread": 1.0},
            station="LTFM",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertEqual(metrics.agreement_bucket, "moderate_agreement")
        self.assertFalse(metrics.divergence_detected)

    def test_high_divergence(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": 20.0, "confidence": 70},
            {"consensus_max": 23.0, "consensus_confidence": 80, "consensus_spread": 0.7},
            station="LTAC",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertEqual(metrics.agreement_bucket, "high_divergence")
        self.assertTrue(metrics.divergence_detected)
        self.assertTrue(metrics.high_divergence_detected)

    def test_missing_data(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": 20.0, "confidence": 70},
            {"consensus_max": None, "consensus_confidence": None},
            station="UUWW",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertTrue(metrics.missing_data)
        self.assertEqual(metrics.agreement_bucket, "missing_data")

    def test_nan_invalid_values(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": float("nan"), "confidence": 70},
            {"consensus_max": 20.0, "consensus_confidence": float("inf")},
            station="LLBG",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertTrue(metrics.missing_data)
        self.assertIsNone(metrics.primary_forecast)
        self.assertIsNone(metrics.consensus_confidence)
        self.assertFalse(math.isnan(metrics.consensus_forecast))

    def test_anomaly_trigger(self):
        monitor = AlignmentMonitor()
        history = [
            {"station": "EGLC", "timestamp_utc": f"2026-04-28T0{i}:00:00+00:00", "agreement_bucket": "high_divergence"}
            for i in range(4)
        ]

        self.assertTrue(monitor.detect_anomaly(history))

    def test_regime_mismatch(self):
        monitor = AlignmentMonitor()
        metrics = monitor.compute(
            {"forecast": 20.0, "confidence": 70, "regime": "clear_warming"},
            {"consensus_max": 20.3, "consensus_confidence": 70, "consensus_regime": "cloud_limited"},
            station="EGLC",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertTrue(metrics.regime_mismatch)
        self.assertFalse(metrics.regime_alignment)

    def test_hourly_log_dedupes_same_hour(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            monitor = AlignmentMonitor(
                hourly_path=Path(tmpdir) / "hourly.jsonl",
                daily_path=Path(tmpdir) / "daily.jsonl",
            )
            metrics = monitor.compute(
                {"forecast": 20.0},
                {"consensus_max": 20.2},
                station="EGLC",
                local_date="2026-04-28",
                timestamp_utc="2026-04-28T08:15:00+00:00",
                metrics_history=[],
            )
            monitor.log_hourly(metrics)
            monitor.log_hourly(metrics)

            self.assertEqual(len(monitor.load_hourly_history()), 1)


if __name__ == "__main__":
    unittest.main()
