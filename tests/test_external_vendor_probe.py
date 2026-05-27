import json
import unittest

from analysis.project_external_vendor_probe import (
    build_external_vendor_probe,
    build_xweather_url,
    parse_xweather_probe_payload,
    probe_ag2,
    probe_xweather,
    redacted_xweather_url,
)


class ExternalVendorProbeTests(unittest.TestCase):
    def test_xweather_url_contains_coordinates_and_credentials(self):
        url = build_xweather_url(
            "conditions",
            lat=48.9694,
            lon=2.4414,
            client_id="id",
            client_secret="secret",
            params={"filter": "1hr", "limit": 3},
        )

        self.assertIn("https://data.api.xweather.com/conditions/48.9694,2.4414", url)
        self.assertIn("client_id=id", url)
        self.assertIn("client_secret=secret", url)
        self.assertIn("filter=1hr", url)

    def test_redacted_xweather_url_does_not_include_real_secret(self):
        url = redacted_xweather_url("forecasts", lat=32.0114, lon=34.8867)

        self.assertIn("%7BXWEATHER_CLIENT_ID%7D", url)
        self.assertIn("%7BXWEATHER_CLIENT_SECRET%7D", url)

    def test_missing_xweather_credentials_blocks_live_probe(self):
        result = probe_xweather(env={}, live=True)

        self.assertEqual(result["status"], "missing_credentials")
        self.assertFalse(result["live_attempted"])

    def test_placeholder_credentials_are_treated_as_missing(self):
        result = probe_xweather(
            env={
                "XWEATHER_CLIENT_ID": "your-xweather-client-id",
                "XWEATHER_CLIENT_SECRET": "your-xweather-client-secret",
            },
            live=True,
        )

        self.assertEqual(result["status"], "missing_credentials")
        self.assertFalse(result["live_attempted"])

    def test_xweather_live_probe_parses_fake_payload(self):
        payload = {
            "success": True,
            "response": [
                {
                    "periods": [
                        {
                            "dateTimeISO": "2026-04-26T20:00:00+02:00",
                            "tempC": 8,
                            "dewpointC": 5,
                            "humidity": 80,
                            "windSpeedKTS": 4,
                        }
                    ]
                }
            ],
        }
        result = probe_xweather(
            env={"XWEATHER_CLIENT_ID": "id", "XWEATHER_CLIENT_SECRET": "secret"},
            live=True,
            fetcher=lambda _url: json.dumps(payload),
        )

        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["live_attempted"])
        self.assertEqual(result["sample_temp_c"], 8)

    def test_parse_xweather_invalid_payload(self):
        parsed = parse_xweather_probe_payload("not-json")

        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["error"], "invalid_json")

    def test_ag2_is_vendor_gated_without_contract_credentials(self):
        result = probe_ag2(env={})

        self.assertEqual(result["status"], "vendor_gated_missing_credentials")

    def test_probe_verdict_missing_credentials(self):
        payload = build_external_vendor_probe(env={}, live=False)

        self.assertEqual(payload["verdict"], "BLOCKED_MISSING_VENDOR_CREDENTIALS")
        self.assertGreaterEqual(len(payload["rows"]), 3)

    def test_probe_verdict_credentials_dry_run(self):
        payload = build_external_vendor_probe(
            env={"XWEATHER_CLIENT_ID": "id", "XWEATHER_CLIENT_SECRET": "secret"},
            live=False,
        )

        self.assertEqual(payload["verdict"], "CREDENTIALS_PRESENT_READY_FOR_LIVE_PROBE")


if __name__ == "__main__":
    unittest.main()
