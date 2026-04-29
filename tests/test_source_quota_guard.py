from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis import project_source_quota_guard as quota


class SourceQuotaGuardTests(unittest.TestCase):
    def test_metoffice_soft_cap_blocks_non_critical_calls(self) -> None:
        now = datetime(2026, 4, 28, 12, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "source_quota_ledger.jsonl"
            for idx in range(300):
                quota.record_source_call(
                    source="metoffice_sitespecific",
                    endpoint="hourly",
                    city="EGLC",
                    status_code=200,
                    ok=True,
                    now=now,
                    path=ledger,
                )

            decision = quota.quota_decision("metoffice_sitespecific", planned_calls=1, now=now, path=ledger)

        self.assertFalse(decision.allowed)
        self.assertEqual(decision.status, "QUOTA_GUARDED")
        self.assertEqual(decision.used_today, 300)

    def test_metoffice_under_cap_is_allowed(self) -> None:
        now = datetime(2026, 4, 28, 12, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "source_quota_ledger.jsonl"
            decision = quota.quota_decision("metoffice_sitespecific", planned_calls=2, now=now, path=ledger)

        self.assertTrue(decision.allowed)
        self.assertEqual(decision.status, "OK")
        self.assertEqual(decision.remaining_soft, 298)

    def test_unknown_cap_source_is_tracked_but_not_blocked(self) -> None:
        now = datetime(2026, 4, 28, 12, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "source_quota_ledger.jsonl"
            decision = quota.quota_decision("meteoblue_multimodel", planned_calls=50, now=now, path=ledger)

        self.assertTrue(decision.allowed)
        self.assertEqual(decision.status, "NO_CAP_CONFIGURED")

    def test_record_source_call_writes_no_secret_fields(self) -> None:
        now = datetime(2026, 4, 28, 12, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "source_quota_ledger.jsonl"
            quota.record_source_call(
                source="metoffice_sitespecific",
                endpoint="hourly",
                city="EGLC",
                status_code=200,
                ok=True,
                now=now,
                path=ledger,
                quota_status="OK",
            )
            row = json.loads(ledger.read_text(encoding="utf-8"))

        self.assertNotIn("api_key", row)
        self.assertNotIn("token", row)
        self.assertEqual(row["source"], "metoffice_sitespecific")


if __name__ == "__main__":
    unittest.main()
