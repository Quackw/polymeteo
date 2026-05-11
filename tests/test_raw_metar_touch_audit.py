import json
import tempfile
import unittest
from pathlib import Path

from scripts.raw_metar_touch_audit import run_raw_metar_touch_audit


def _snapshot(timestamp, *, bucket, touch_active=False, final_bucket=29, status="wu_source_open_day"):
    payload = {
        "timestamp_utc": timestamp,
        "local_date": "2026-05-06",
        "local_time": timestamp[11:16],
        "icao": "ZSPD",
        "city": "Shanghai",
        "observed": {
            "temperature_truth_bucket": final_bucket,
            "temperature_truth_status": status,
            "market_reference_bucket": final_bucket,
        },
    }
    if touch_active:
        payload["raw_metar_touch"] = {
            "active": True,
            "severity": "red",
            "raw_temp_c": bucket,
            "raw_bucket": bucket,
            "reference_bucket": 29,
            "market_leader_probability": 0.96,
        }
    return payload


class RawMetarTouchAuditTests(unittest.TestCase):
    def test_audit_classifies_confirmed_touch_after_final_update(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            snapshot_dir = root / "snapshots"
            snapshot_dir.mkdir()
            rows = [
                _snapshot("2026-05-06T06:45:00+00:00", bucket=30, touch_active=True, final_bucket=29),
                _snapshot("2026-05-06T10:00:00+00:00", bucket=30, final_bucket=30, status="market_confirmed"),
            ]
            (snapshot_dir / "2026-05-06.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )

            result = run_raw_metar_touch_audit(
                snapshot_dir=snapshot_dir,
                report_path=root / "report.md",
                json_path=root / "latest.json",
            )
            payload = json.loads((root / "latest.json").read_text(encoding="utf-8"))

        self.assertEqual(result["event_count"], 1)
        self.assertEqual(result["confirmed_count"], 1)
        self.assertEqual(payload["events"][0]["outcome"], "confirmed")

    def test_audit_keeps_open_day_as_pending(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            snapshot_dir = root / "snapshots"
            snapshot_dir.mkdir()
            rows = [
                _snapshot("2026-05-06T06:45:00+00:00", bucket=30, touch_active=True, final_bucket=29),
                _snapshot("2026-05-06T07:00:00+00:00", bucket=30, final_bucket=29, status="wu_source_open_day"),
            ]
            (snapshot_dir / "2026-05-06.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )

            result = run_raw_metar_touch_audit(
                snapshot_dir=snapshot_dir,
                report_path=root / "report.md",
                json_path=root / "latest.json",
            )
            payload = json.loads((root / "latest.json").read_text(encoding="utf-8"))

        self.assertEqual(result["event_count"], 1)
        self.assertEqual(result["resolved_count"], 0)
        self.assertEqual(payload["events"][0]["outcome"], "pending_false_so_far")


if __name__ == "__main__":
    unittest.main()
