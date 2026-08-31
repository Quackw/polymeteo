import unittest
import tempfile
from datetime import date
from pathlib import Path

from scripts.iem_asos_backfill_fetcher import (
    FetchCandidate,
    FetchGroup,
    looks_like_iem_csv,
    main as fetcher_main,
    run_fetch,
    select_fetch_groups,
)


class IemAsosBackfillFetcherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp_dir = Path(temporary.name)

    def test_select_fetch_groups_filters_stale_gap_and_groups_network_candidates(self):
        plan_rows = [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "iem_station": "UUWW",
                "network": "RU__ASOS",
                "network_priority": "1",
                "start_date": "2025-08-01",
                "end_date_exclusive": "2025-09-01",
                "output_hint": "data/raw/iem_asos/uuww_RU__ASOS_2025_08.csv",
                "url": "https://example.test/1",
            },
            {
                "icao": "UUWW",
                "city": "Moscow",
                "iem_station": "UUWW",
                "network": "RU_ASOS",
                "network_priority": "2",
                "start_date": "2025-08-01",
                "end_date_exclusive": "2025-09-01",
                "output_hint": "data/raw/iem_asos/uuww_RU_ASOS_2025_08.csv",
                "url": "https://example.test/2",
            },
            {
                "icao": "EGLC",
                "city": "London",
                "iem_station": "EGLC",
                "network": "GB__ASOS",
                "network_priority": "1",
                "start_date": "2025-08-01",
                "end_date_exclusive": "2025-09-01",
                "output_hint": "data/raw/iem_asos/eglc_GB__ASOS_2025_08.csv",
                "url": "https://example.test/3",
            },
        ]
        audit_rows = [
            {"icao": "UUWW", "archive_status": "stale_ready", "last_date": "2025-08-25"},
            {"icao": "EGLC", "archive_status": "ready", "last_date": "2026-04-27"},
        ]

        groups = select_fetch_groups(
            plan_rows,
            audit_rows,
            only_stale=True,
            gap_only=True,
        )

        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].icao, "UUWW")
        self.assertEqual(groups[0].start_date, date(2025, 8, 1))
        self.assertEqual([candidate.network for candidate in groups[0].candidates], ["RU__ASOS", "RU_ASOS"])

    def test_looks_like_iem_csv_rejects_rate_limit_and_html(self):
        ok, reason, rows = looks_like_iem_csv("station,valid,tmpc\nUUWW,2026-01-01 00:00,1.0\n")
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")
        self.assertEqual(rows, 1)

        ok, reason, rows = looks_like_iem_csv("Too many requests from your IP address, slow down.")
        self.assertFalse(ok)
        self.assertEqual(reason, "rate_limited")
        self.assertEqual(rows, 0)

        ok, reason, rows = looks_like_iem_csv("<html><body>error</body></html>")
        self.assertFalse(ok)
        self.assertEqual(reason, "html_response")
        self.assertEqual(rows, 0)

    def test_run_fetch_uses_fallback_candidate_after_invalid_response(self):
        group = FetchGroup(
            icao="LLBG",
            city="Tel Aviv",
            iem_station="LLBG",
            start_date=date(2026, 1, 1),
            end_date_exclusive=date(2026, 2, 1),
            candidates=(
                FetchCandidate("IL__ASOS", 1, "https://example.test/bad", self.tmp_dir / "llbg_bad.csv"),
                FetchCandidate("IL_ASOS", 2, "https://example.test/good", self.tmp_dir / "llbg_good.csv"),
            ),
        )

        def fake_fetcher(url: str) -> str:
            if url.endswith("/bad"):
                return "Too many requests from your IP address, slow down."
            return "station,valid,tmpc\nLLBG,2026-01-01 00:00,12.0\n"

        rows = run_fetch([group], execute=True, delay_sec=0, fetcher=fake_fetcher)

        self.assertEqual(rows[0]["status"], "downloaded")
        self.assertEqual(rows[0]["selected_network"], "IL_ASOS")
        self.assertEqual(rows[0]["rows"], 1)
        self.assertTrue((self.tmp_dir / "llbg_good.csv").is_file())

    def test_main_allows_custom_manifest_paths_in_dry_run(self):
        tmp_dir = self.tmp_dir
        plan_path = tmp_dir / "iem_asos_plan_test.csv"
        audit_path = tmp_dir / "iem_asos_audit_test.csv"
        manifest_csv = tmp_dir / "iem_asos_manifest_test.csv"
        manifest_md = tmp_dir / "iem_asos_manifest_test.md"

        plan_path.write_text(
            "\n".join(
                [
                    "icao,city,iem_station,network,network_priority,start_date,end_date_exclusive,output_hint,url",
                    "UUWW,Moscow,UUWW,RU__ASOS,1,2026-05-01,2026-05-10,data/raw/iem_asos/uuww_RU__ASOS_2026_05.csv,https://example.test/uuww",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        audit_path.write_text("icao,archive_status,last_date\nUUWW,ready,2026-05-05\n", encoding="utf-8")

        manifest_csv.unlink(missing_ok=True)
        manifest_md.unlink(missing_ok=True)

        exit_code = fetcher_main(
            [
                "--plan",
                str(plan_path),
                "--audit",
                str(audit_path),
                "--manifest-csv",
                str(manifest_csv),
                "--manifest-md",
                str(manifest_md),
                "--limit",
                "5",
            ]
        )
        self.assertEqual(exit_code, 0)
        self.assertTrue(manifest_csv.exists())
        self.assertTrue(manifest_md.exists())
        self.assertIn("UUWW", manifest_csv.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
