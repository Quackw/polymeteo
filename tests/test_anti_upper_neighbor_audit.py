import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.anti_upper_neighbor_audit import run_anti_upper_neighbor_audit


class AntiUpperNeighborAuditTests(unittest.TestCase):
    def write_snapshot_file(self, root: Path, rows):
        snapshot_dir = root / "snapshots"
        snapshot_dir.mkdir()
        path = snapshot_dir / "2026-05-07.jsonl"
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
        return snapshot_dir

    def test_audit_marks_saved_bad_entry_when_upper_neighbor_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot_dir = self.write_snapshot_file(
                root,
                [
                    {
                        "timestamp_utc": "2026-05-07T10:00:00+00:00",
                        "local_date": "2026-05-07",
                        "local_time": "13:00",
                        "icao": "EGLC",
                        "city": "London",
                        "signals": {
                            "anti_upper_neighbor_guard_active": True,
                            "anti_upper_neighbor_guard_level": "hard",
                            "anti_upper_neighbor_guard_reason": "верхний сосед должен подтвердиться",
                            "contract_label": "15",
                            "edge_pct": 0.18,
                        },
                        "observed": {
                            "temperature_truth_bucket": 14,
                            "temperature_truth_status": "market_confirmed",
                        },
                    },
                    {
                        "timestamp_utc": "2026-05-07T16:00:00+00:00",
                        "local_date": "2026-05-07",
                        "local_time": "19:00",
                        "icao": "EGLC",
                        "city": "London",
                        "signals": {},
                        "observed": {
                            "temperature_truth_bucket": 14,
                            "temperature_truth_status": "market_confirmed",
                        },
                    },
                ],
            )

            result = run_anti_upper_neighbor_audit(
                snapshot_dir=snapshot_dir,
                report_path=root / "report.md",
                json_path=root / "latest.json",
            )

            payload = json.loads((root / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(result["event_count"], 1)
            self.assertEqual(result["saved_bad_entry_count"], 1)
            self.assertEqual(payload["events"][0]["outcome"], "saved_bad_entry")
            self.assertIn("EGLC", (root / "report.md").read_text(encoding="utf-8"))

    def test_night_runner_anti_upper_neighbor_audit_is_fail_open(self):
        with patch(
            "scripts.anti_upper_neighbor_audit.run_anti_upper_neighbor_audit",
            return_value={"event_count": 1, "resolved_count": 1, "saved_bad_entry_count": 1, "resolved_save_rate": 1.0},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_anti_upper_neighbor_audit_maintenance())

        with patch(
            "scripts.anti_upper_neighbor_audit.run_anti_upper_neighbor_audit",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_anti_upper_neighbor_audit_maintenance())


if __name__ == "__main__":
    unittest.main()
