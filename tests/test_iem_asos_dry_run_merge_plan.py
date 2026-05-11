import unittest

from scripts.iem_asos_dry_run_merge_plan import build_daily_plan, build_hourly_plan, summarize_plan


class IemAsosDryRunMergePlanTests(unittest.TestCase):
    def test_build_daily_plan_maps_actions_to_approval_states(self):
        rows = [
            {
                "icao": "LLBG",
                "local_date": "2026-05-03",
                "merge_action": "append_candidate",
                "shadow_daily_max_c": "25.0",
                "shadow_time_local": "2026-05-03T10:20+03:00",
                "observation_count": "48",
            },
            {
                "icao": "UUWW",
                "local_date": "2025-08-25",
                "merge_action": "replace_low_coverage_existing_review",
                "shadow_daily_max_c": "15.0",
                "existing_daily_max_c": "11.0",
                "existing_observation_count": "2",
                "observation_count": "55",
            },
            {
                "icao": "UUWW",
                "local_date": "2026-05-06",
                "merge_action": "append_candidate_low_coverage_review",
                "shadow_daily_max_c": "17.0",
                "observation_count": "6",
            },
            {
                "icao": "LLBG",
                "local_date": "2026-01-01",
                "merge_action": "match",
                "shadow_daily_max_c": "19.0",
            },
        ]

        plan = build_daily_plan(rows)

        self.assertEqual(len(plan), 3)
        self.assertEqual(plan[0]["approval_state"], "auto_candidate")
        self.assertEqual(plan[1]["approval_state"], "manual_approval_required")
        self.assertEqual(plan[2]["approval_state"], "deferred_current_day")

    def test_build_hourly_plan_includes_auto_and_manual_but_not_deferred(self):
        daily_plan = [
            {
                "icao": "LLBG",
                "local_date": "2026-05-03",
                "operation": "append_daily_and_hourly",
                "approval_state": "auto_candidate",
                "target_hourly_path": "reports/analysis/llbg_hourly_archive.csv",
            },
            {
                "icao": "UUWW",
                "local_date": "2026-05-06",
                "operation": "defer_until_day_complete",
                "approval_state": "deferred_current_day",
                "target_hourly_path": "reports/analysis/moscow_hourly_archive.csv",
            },
        ]
        rows = [
            {
                "icao": "LLBG",
                "local_date": "2026-05-03",
                "timestamp_utc": "2026-05-03T00:00:00Z",
                "timestamp_local": "2026-05-03T03:00+03:00",
                "temp_c": "20.0",
            },
            {
                "icao": "UUWW",
                "local_date": "2026-05-06",
                "timestamp_utc": "2026-05-06T00:00:00Z",
                "timestamp_local": "2026-05-06T03:00+03:00",
                "temp_c": "17.0",
            },
        ]

        hourly = build_hourly_plan(rows, daily_plan)

        self.assertEqual(len(hourly), 1)
        self.assertEqual(hourly[0]["icao"], "LLBG")
        self.assertEqual(hourly[0]["source_name"], "IEM_ASOS_BACKFILL_SUPPORT")

    def test_summarize_plan_counts_daily_and_hourly_by_station(self):
        daily = [
            {"icao": "AAA", "approval_state": "auto_candidate"},
            {"icao": "AAA", "approval_state": "manual_approval_required"},
            {"icao": "BBB", "approval_state": "deferred_current_day"},
        ]
        hourly = [{"icao": "AAA"}, {"icao": "AAA"}]

        summary = summarize_plan(daily, hourly)

        self.assertEqual(summary[0]["icao"], "AAA")
        self.assertEqual(summary[0]["auto_candidate_daily"], 1)
        self.assertEqual(summary[0]["manual_review_daily"], 1)
        self.assertEqual(summary[0]["candidate_hourly_rows"], 2)
        self.assertEqual(summary[1]["deferred_daily"], 1)


if __name__ == "__main__":
    unittest.main()
