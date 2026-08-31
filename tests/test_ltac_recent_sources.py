import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

missing_optional_dependency = None

try:
    import pandas as pd
    from scripts import ltac_live_ingest as ingest
    from scripts import ltac_runtime_paths as runtime_paths
    from scripts import ltac_today_nowcast as nowcast
    from scripts import ltac_today_nowcast_operational_helpers as nowcast_helpers
except ModuleNotFoundError as exc:
    missing_optional_dependency = exc.name
    pd = None
    ingest = None
    runtime_paths = None
    nowcast = None


def _write_iem_csv(path: Path, rows):
    normalized = []
    for row in rows:
        item = dict(row)
        for key in ["skyc1", "skyc2", "skyc3", "skyc4", "wxcodes", "metar"]:
            item.setdefault(key, "")
        for key in ["skyl1", "skyl2", "skyl3", "skyl4"]:
            item.setdefault(key, "")
        normalized.append(item)
    pd.DataFrame(normalized).to_csv(path, index=False)


@unittest.skipIf(
    pd is None,
    f"optional LTAC dependency is not installed: {missing_optional_dependency}",
)
class LtacRecentSourceTests(unittest.TestCase):
    def test_runtime_paths_resolves_latest_recent_iem_snapshot(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            live_sources = base / "live_sources"
            ltac_current = base / "ltac_current"
            live_sources.mkdir(parents=True, exist_ok=True)
            ltac_current.mkdir(parents=True, exist_ok=True)

            live_snapshot = live_sources / "ltac_iem_latest.csv"
            older_recent = ltac_current / "ltac_iem_recent_2026-04-20_2026-04-21.csv"
            newer_recent = ltac_current / "ltac_iem_recent_2026-04-21_2026-04-22.csv"
            for path in [live_snapshot, older_recent, newer_recent]:
                path.write_text("valid,tmpf\n", encoding="utf-8")

            older_mtime = datetime(2026, 4, 21, 10, 0).timestamp()
            live_mtime = datetime(2026, 4, 21, 20, 0).timestamp()
            newer_mtime = datetime(2026, 4, 22, 10, 0).timestamp()
            os.utime(older_recent, (older_mtime, older_mtime))
            os.utime(live_snapshot, (live_mtime, live_mtime))
            os.utime(newer_recent, (newer_mtime, newer_mtime))

            orig_live_snapshot = runtime_paths.LIVE_IEM_SNAPSHOT_PATH
            orig_current_dir = runtime_paths.LTAC_CURRENT_DIR
            try:
                runtime_paths.LIVE_IEM_SNAPSHOT_PATH = live_snapshot
                runtime_paths.LTAC_CURRENT_DIR = ltac_current
                resolved = runtime_paths.resolve_latest_ltac_recent_iem_path()
            finally:
                runtime_paths.LIVE_IEM_SNAPSHOT_PATH = orig_live_snapshot
                runtime_paths.LTAC_CURRENT_DIR = orig_current_dir

            self.assertEqual(resolved, newer_recent)

    def test_recent_iem_to_obs_prefers_fresher_raw_snapshot_over_stale_live_canonical(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            canonical_path = base / "current_day_observations.csv"
            raw_path = base / "ltac_iem_latest.csv"

            canonical = pd.DataFrame(
                [
                    {
                        "timestamp_utc": "2026-04-16T21:00:00Z",
                        "timestamp_local": "2026-04-17T00:00:00+03:00",
                        "date_local": "2026-04-17",
                        "hour_local": 0,
                        "air_temperature_c": 9.0,
                        "dew_point_c": 2.0,
                        "dew_point_depression_c": 7.0,
                        "pressure_reference_hpa": 1015.0,
                        "wind_direction_deg": 30.0,
                        "wind_sector": "NE",
                        "wind_speed_kt": 4.0,
                        "gust_kt": 6.0,
                        "visibility_km": 10.0,
                        "cloud_fraction": 0.1,
                        "ceiling_ft": 12000.0,
                        "present_weather_codes": "",
                        "raw_metar": "METAR1",
                        "temp_trend_30m_c": 0.1,
                        "temp_trend_60m_c": 0.2,
                        "temp_trend_120m_c": 0.4,
                        "pressure_trend_30m_hpa": 0.1,
                        "pressure_trend_60m_hpa": 0.1,
                        "pressure_trend_120m_hpa": 0.2,
                    },
                    {
                        "timestamp_utc": "2026-04-17T09:00:00Z",
                        "timestamp_local": "2026-04-18T12:00:00+03:00",
                        "date_local": "2026-04-18",
                        "hour_local": 12,
                        "air_temperature_c": 16.0,
                        "dew_point_c": 3.0,
                        "dew_point_depression_c": 13.0,
                        "pressure_reference_hpa": 1014.0,
                        "wind_direction_deg": 60.0,
                        "wind_sector": "NE",
                        "wind_speed_kt": 7.0,
                        "gust_kt": 9.0,
                        "visibility_km": 10.0,
                        "cloud_fraction": 0.2,
                        "ceiling_ft": 10000.0,
                        "present_weather_codes": "",
                        "raw_metar": "METAR2",
                        "temp_trend_30m_c": 0.1,
                        "temp_trend_60m_c": 0.2,
                        "temp_trend_120m_c": 0.4,
                        "pressure_trend_30m_hpa": 0.1,
                        "pressure_trend_60m_hpa": 0.1,
                        "pressure_trend_120m_hpa": 0.2,
                    },
                ]
            )
            canonical.to_csv(canonical_path, index=False)

            _write_iem_csv(
                raw_path,
                [
                    {
                        "valid": "2026-04-21T21:00:00Z",
                        "tmpf": 59,
                        "dwpf": 41,
                        "alti": 29.95,
                        "mslp": 1014.5,
                        "drct": 20,
                        "sknt": 4,
                        "gust": 6,
                        "vsby": 6,
                        "skyc1": "FEW",
                        "skyl1": 100,
                        "wxcodes": "",
                        "metar": "RAW1",
                    },
                    {
                        "valid": "2026-04-22T06:00:00Z",
                        "tmpf": 68,
                        "dwpf": 43,
                        "alti": 29.93,
                        "mslp": 1012.0,
                        "drct": 40,
                        "sknt": 7,
                        "gust": 10,
                        "vsby": 6,
                        "skyc1": "SCT",
                        "skyl1": 120,
                        "wxcodes": "",
                        "metar": "RAW2",
                    },
                ],
            )

            orig_canonical = nowcast.LIVE_CANONICAL_OBS_PATH
            orig_resolver = nowcast_helpers.resolve_latest_ltac_recent_iem_path
            orig_now = nowcast.now_local_dt
            try:
                nowcast.LIVE_CANONICAL_OBS_PATH = canonical_path
                nowcast_helpers.resolve_latest_ltac_recent_iem_path = lambda: raw_path
                nowcast.now_local_dt = lambda: datetime(2026, 4, 22, 12, 0, tzinfo=nowcast.LOCAL_TZ)
                obs = nowcast.recent_iem_to_obs()
            finally:
                nowcast.LIVE_CANONICAL_OBS_PATH = orig_canonical
                nowcast_helpers.resolve_latest_ltac_recent_iem_path = orig_resolver
                nowcast.now_local_dt = orig_now

            self.assertEqual(obs["date_local"].max().isoformat(), "2026-04-22")
            self.assertAlmostEqual(float(obs["air_temperature_c"].iloc[-1]), 20.0, places=1)

    def test_load_fallback_obs_prefers_fresher_raw_snapshot_over_stale_live_canonical(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            canonical_path = base / "current_day_observations.csv"
            raw_path = base / "ltac_iem_latest.csv"

            pd.DataFrame(
                [
                    {
                        "timestamp_utc": "2026-04-16T21:00:00Z",
                        "timestamp_local": "2026-04-17T00:00:00+03:00",
                        "date_local": "2026-04-17",
                        "air_temperature_c": 9.0,
                        "pressure_reference_hpa": 1015.0,
                    },
                    {
                        "timestamp_utc": "2026-04-17T09:00:00Z",
                        "timestamp_local": "2026-04-18T12:00:00+03:00",
                        "date_local": "2026-04-18",
                        "air_temperature_c": 16.0,
                        "pressure_reference_hpa": 1014.0,
                    },
                ]
            ).to_csv(canonical_path, index=False)

            _write_iem_csv(
                raw_path,
                [
                    {"valid": "2026-04-21T21:00:00Z", "tmpf": 59, "dwpf": 41, "alti": 29.95, "mslp": 1014.5, "drct": 20, "sknt": 4, "gust": 6, "vsby": 6},
                    {"valid": "2026-04-22T06:00:00Z", "tmpf": 68, "dwpf": 43, "alti": 29.93, "mslp": 1012.0, "drct": 40, "sknt": 7, "gust": 10, "vsby": 6},
                ],
            )

            orig_canonical = ingest.FALLBACK_CANONICAL_PATH
            orig_resolver = ingest.resolve_latest_ltac_recent_iem_path
            try:
                ingest.FALLBACK_CANONICAL_PATH = canonical_path
                ingest.resolve_latest_ltac_recent_iem_path = lambda: raw_path
                obs, source = ingest.load_fallback_obs()
            finally:
                ingest.FALLBACK_CANONICAL_PATH = orig_canonical
                ingest.resolve_latest_ltac_recent_iem_path = orig_resolver

            self.assertIsNotNone(obs)
            self.assertEqual(source, f"recent_iem_raw_fallback:{raw_path.name}")
            self.assertEqual(obs["date_local"].max().isoformat(), "2026-04-22")

    def test_prepare_history_for_checkpoint_falls_back_to_12_when_h14_history_is_unavailable(self):
        hist = pd.DataFrame(
            [
                {
                    "date_local": date(2026, 4, 20),
                    "h12_temp_c": 18.0,
                }
            ]
        )
        prepared, effective_hour, reason = nowcast.prepare_history_for_checkpoint(
            hist,
            14,
            observation_history_loader=lambda: pd.DataFrame(),
            history_augmenter=lambda frame, obs: frame,
        )

        self.assertEqual(effective_hour, 12)
        self.assertIn("h14_history_unavailable", reason)
        self.assertEqual(list(prepared.columns), list(hist.columns))


if __name__ == "__main__":
    unittest.main()
