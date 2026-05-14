from datetime import datetime
from unittest import TestCase

from scripts.backtest_engine import HourlyObservation, replay_wellington_post_peak_cap_guard
from scripts.build_wellington_readiness import (
    build_nearby_rows,
    build_wu_iem_comparison,
    summarize_market,
    summarize_shadow_journal,
    summarize_wu_iem_comparison,
    summarize_wu_web_probe,
)


class WellingtonReadinessTests(TestCase):
    def test_nearby_rows_mark_ohakea_as_sparse_context_only(self) -> None:
        rows = build_nearby_rows()

        self.assertEqual(rows[0]["icao"], "NZOH")
        self.assertEqual(rows[0]["status"], "SPARSE_CONTEXT_ONLY")
        self.assertAlmostEqual(rows[0]["distance_km"], 134.8, places=1)

    def test_market_summary_counts_wellington_tail_like_days(self) -> None:
        summary = summarize_market(
            [
                {"city": "Wellington", "contract_date_iso": "2026-04-01", "winning_position": "edge", "source_hints": ["wunderground"]},
                {"city": "Wellington", "contract_date_iso": "2026-04-02", "winning_position": "near_edge", "source_hints": ["wunderground"]},
                {"city": "London", "contract_date_iso": "2026-04-01", "winning_position": "center", "source_hints": ["wunderground"]},
            ]
        )

        self.assertEqual(summary["city_days"], 2)
        self.assertEqual(summary["tail_like_days"], 2)
        self.assertEqual(summary["tail_like_rate"], 1.0)

    def test_post_peak_cap_guard_skips_already_tagged_strike(self) -> None:
        hourly = [
            _obs("2026-05-01T14:00:00", 17.0),
            _obs("2026-05-01T15:00:00", 16.0),
        ]

        cards = replay_wellington_post_peak_cap_guard("NZWN", hourly, {"2026-05-01": 17.0}, 0.40)

        self.assertEqual(cards, [])

    def test_post_peak_cap_guard_fires_when_next_integer_was_not_tagged(self) -> None:
        hourly = [
            _obs("2026-05-01T14:00:00", 15.0),
            _obs("2026-05-01T15:00:00", 16.0),
        ]

        cards = replay_wellington_post_peak_cap_guard("NZWN", hourly, {"2026-05-01": 16.0}, 0.40)

        self.assertEqual(len(cards), 1)
        self.assertTrue(cards[0].win)
        self.assertEqual(cards[0].strike, 17.0)

    def test_wu_iem_comparison_flags_bucket_divergence(self) -> None:
        rows = build_wu_iem_comparison(
            [{"local_date": "2026-05-12", "daily_max_c": "16.0", "observation_count": "48"}],
            {"validTimeLocal": ["2026-05-12T07:00:00+1200"], "temperatureMax": [18]},
        )
        summary = summarize_wu_iem_comparison(rows)

        self.assertEqual(rows[0]["bucket_match"], "false")
        self.assertEqual(summary["status"], "BLOCKED_WU_IEM_DIVERGENCE")

    def test_wu_web_probe_summary_can_resolve_v3_conflict(self) -> None:
        summary = summarize_wu_web_probe(
            [
                {
                    "market_matches_wu_web_v1": "true",
                    "market_matches_wu_v3_api": "false",
                    "market_matches_iem_nzwn": "true",
                    "wu_web_matches_iem": "true",
                }
                for _ in range(10)
            ]
        )

        self.assertEqual(summary["status"], "WU_WEB_MARKET_ALIGNED")
        self.assertEqual(summary["market_wu_web_match_rate"], 1.0)
        self.assertEqual(summary["market_wu_v3_match_rate"], 0.0)

    def test_shadow_journal_is_seeded_until_forward_snapshots_exist(self) -> None:
        summary = summarize_shadow_journal(
            [
                {
                    "local_date": f"2026-04-{day:02d}",
                    "market_matches_wu_web_v1": "true",
                    "wu_web_matches_iem": "true",
                    "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                }
                for day in range(1, 31)
            ]
        )

        self.assertEqual(summary["status"], "SEEDED_COLLECTING_FORWARD")
        self.assertEqual(summary["forward_snapshot_entries"], 0)


def _obs(local_iso: str, temp_c: float) -> HourlyObservation:
    local_dt = datetime.fromisoformat(local_iso)
    return HourlyObservation(
        icao="NZWN",
        local_date=local_dt.date().isoformat(),
        local_dt=local_dt,
        temp_c=temp_c,
        dewpoint_c=8.0,
        wind_speed_kt=15.0,
        wind_dir_deg=350.0,
        cloud_cover_category="BKN",
        raw_metar="",
    )
