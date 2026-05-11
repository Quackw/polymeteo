import json
import tempfile
import unittest
from pathlib import Path

from scripts import gamma_anchor


class GammaAnchorTests(unittest.TestCase):
    def test_open_meteo_fetch_retries_then_returns_anchor(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(
                    {
                        "daily": {
                            "time": ["2026-05-02"],
                            "temperature_2m_max": [25.1],
                        }
                    }
                ).encode("utf-8")

        original_urlopen = gamma_anchor.urllib.request.urlopen
        original_sleep = gamma_anchor.time.sleep
        attempts = []
        sleeps = []

        def fake_urlopen(_url, timeout=0):
            attempts.append(timeout)
            if len(attempts) < 3:
                raise TimeoutError("synthetic timeout")
            return FakeResponse()

        try:
            gamma_anchor.urllib.request.urlopen = fake_urlopen
            gamma_anchor.time.sleep = lambda seconds: sleeps.append(seconds)
            result = gamma_anchor.fetch_open_meteo_anchor(
                latitude=48.3667,
                longitude=11.7833,
                timezone_name="Europe/Berlin",
                target_date="2026-05-02",
            )
        finally:
            gamma_anchor.urllib.request.urlopen = original_urlopen
            gamma_anchor.time.sleep = original_sleep

        self.assertEqual(attempts, [3.0, 5.0, 10.0])
        self.assertEqual(sleeps, [1, 2])
        self.assertEqual(result["anchor_tmax"], 25.1)
        self.assertEqual(result["anchor_status"], "ready")
        self.assertFalse(result["trade_blocked"])

    def test_open_meteo_fetch_fails_closed_after_retries(self):
        original_urlopen = gamma_anchor.urllib.request.urlopen
        original_sleep = gamma_anchor.time.sleep
        attempts = []

        def fake_urlopen(_url, timeout=0):
            attempts.append(timeout)
            raise TimeoutError("synthetic timeout")

        try:
            gamma_anchor.urllib.request.urlopen = fake_urlopen
            gamma_anchor.time.sleep = lambda _seconds: None
            result = gamma_anchor.fetch_open_meteo_anchor(
                latitude=48.3667,
                longitude=11.7833,
                timezone_name="Europe/Berlin",
                target_date="2026-05-02",
            )
        finally:
            gamma_anchor.urllib.request.urlopen = original_urlopen
            gamma_anchor.time.sleep = original_sleep

        self.assertEqual(attempts, [3.0, 5.0, 10.0])
        self.assertIsNone(result["anchor_tmax"])
        self.assertEqual(result["anchor_status"], "critical_anchor_failure")
        self.assertEqual(result["flag"], "[⚠️ CRITICAL ANCHOR FAILURE]")
        self.assertEqual(result["risk_grade"], "D")
        self.assertTrue(result["trade_blocked"])

    def test_cached_fallback_anchor_is_not_reused(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(
                    {
                        "daily": {
                            "time": ["2026-05-02"],
                            "temperature_2m_max": [25.1],
                        }
                    }
                ).encode("utf-8")

        original_urlopen = gamma_anchor.urllib.request.urlopen
        original_sleep = gamma_anchor.time.sleep
        try:
            gamma_anchor.urllib.request.urlopen = lambda _url, timeout=0: FakeResponse()
            gamma_anchor.time.sleep = lambda _seconds: None
            with tempfile.TemporaryDirectory() as tmpdir:
                cache_path = Path(tmpdir) / "gamma_anchors.json"
                cache_path.write_text(
                    json.dumps(
                        {
                            "EDDM:2026-05-02": {
                                "anchor_tmax": 99.0,
                                "anchor_source": "fallback_forecast",
                                "anchor_status": "fallback_forecast",
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                result = gamma_anchor.get_or_create_morning_anchor(
                    "EDDM",
                    {"lat": 48.3667, "lon": 11.7833, "tz": "Europe/Berlin"},
                    target_local_date="2026-05-02",
                    cache_path=cache_path,
                    freeze=False,
                )
        finally:
            gamma_anchor.urllib.request.urlopen = original_urlopen
            gamma_anchor.time.sleep = original_sleep

        self.assertEqual(result["anchor_tmax"], 25.1)
        self.assertEqual(result["anchor_source"], "open_meteo")


if __name__ == "__main__":
    unittest.main()
