import copy
import json
from pathlib import Path
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import polymeteo_unified as pm


class SourceDayMaxEarlyPersistenceV1Tests(unittest.TestCase):
    def setUp(self):
        self.icao = "EHAM"
        self.original = copy.deepcopy(pm.state[self.icao])

    def tearDown(self):
        pm.state[self.icao].clear()
        pm.state[self.icao].update(self.original)

    def test_new_max_is_persisted_with_station_day_receipt(self):
        fixed_now = datetime(2026, 8, 28, 10, 7, 13, tzinfo=timezone.utc)
        st = pm.state[self.icao]
        st.update(
            {
                "day_max": 20.0,
                "day_max_time_local": "11:30",
                "day_max_hour_local": 11.5,
                "day_max_time_unknown": False,
                "day_max_source_persisted_at_utc": None,
            }
        )

        with patch.object(pm, "_apply_saved_day_max_floor_to_state"), patch.object(
            pm, "save_day_state"
        ) as save_state:
            receipt = pm.persist_station_day_max_before_slow_context(
                self.icao, 21.0, now_utc=fixed_now
            )

        self.assertTrue(receipt["advanced"])
        self.assertEqual(receipt["old_max"], 20.0)
        self.assertEqual(receipt["new_max"], 21.0)
        self.assertEqual(receipt["persisted_at_utc"], "2026-08-28T10:07:13+00:00")
        self.assertEqual(st["day_max"], 21.0)
        self.assertEqual(st["day_max_source_persisted_at_utc"], receipt["persisted_at_utc"])
        save_state.assert_called_once_with()

    def test_new_max_binds_the_exact_source_clock_and_observation(self):
        fixed_now = datetime(2026, 8, 28, 10, 7, 13, tzinfo=timezone.utc)
        st = pm.state[self.icao]
        st["day_max"] = 20.0
        source_receipt = {
            "provider": "weather_underground",
            "observation": {
                "observed_at_utc": "2026-08-28T10:05:00+00:00",
                "temp_c": 21.0,
                "source": "weather_underground",
            },
            "source_observation_id": "wu-21",
            "source_first_seen_at_utc": "2026-08-28T10:07:11+00:00",
            "status": "PROVEN",
            "source_first_seen_by_id": {
                "wu-21": "2026-08-28T10:07:11+00:00"
            },
        }

        with tempfile.TemporaryDirectory() as temporary, patch.object(
            pm, "_apply_saved_day_max_floor_to_state"
        ), patch.object(pm, "save_day_state"), patch.object(
            pm, "SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE",
            Path(temporary) / "latest.json",
        ), patch.object(
            pm, "SOURCE_HIGH_WATER_RECEIPT_JOURNAL_FILE",
            Path(temporary) / "receipts.jsonl",
        ):
            result = pm.persist_station_day_max_before_slow_context(
                self.icao, 21.0, now_utc=fixed_now,
                source_receipt=source_receipt,
            )
            self.assertTrue(result["source_high_water_receipt_id"])

        self.assertEqual(st["day_max_source_provider"], "weather_underground")
        self.assertEqual(st["day_max_source_observation"]["temp_c"], 21.0)
        self.assertEqual(st["day_max_source_observation_id"], "wu-21")
        self.assertEqual(
            st["day_max_source_first_seen_at"],
            "2026-08-28T10:07:11+00:00",
        )
        self.assertEqual(st["day_max_source_first_seen_status"], "PROVEN")

    def test_source_receipt_normalizes_datetime_observation_fields(self):
        fixed_now = datetime(2026, 8, 29, 16, 5, 0, tzinfo=timezone.utc)
        st = pm.state[self.icao]
        st["day_max"] = 20.0
        source_receipt = {
            "provider": "weather_underground",
            "observation": {
                "observed_at_utc": fixed_now,
                "nested": {"provider_clock": fixed_now},
                "temp_c": 21.0,
            },
            "source_observation_id": "wu-datetime-21",
            "source_first_seen_at_utc": "2026-08-29T16:05:01+00:00",
            "status": "PROVEN",
        }

        with tempfile.TemporaryDirectory() as temporary, patch.object(
            pm, "_apply_saved_day_max_floor_to_state"
        ), patch.object(pm, "save_day_state"), patch.object(
            pm, "SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE",
            Path(temporary) / "latest.json",
        ), patch.object(
            pm, "SOURCE_HIGH_WATER_RECEIPT_JOURNAL_FILE",
            Path(temporary) / "receipts.jsonl",
        ):
            result = pm.persist_station_day_max_before_slow_context(
                self.icao, 21.0, now_utc=fixed_now,
                source_receipt=source_receipt,
            )
            payload = json.loads((Path(temporary) / "latest.json").read_text())

        self.assertTrue(result["source_high_water_receipt_id"])
        self.assertEqual(
            payload["source_observation"]["observed_at_utc"],
            "2026-08-29T16:05:00+00:00",
        )
        self.assertEqual(
            payload["source_observation"]["nested"]["provider_clock"],
            "2026-08-29T16:05:00+00:00",
        )

    def test_equal_or_lower_temperature_does_not_rewrite_state(self):
        st = pm.state[self.icao]
        st["day_max"] = 21.0

        with patch.object(pm, "_apply_saved_day_max_floor_to_state"), patch.object(
            pm, "save_day_state"
        ) as save_state:
            receipt = pm.persist_station_day_max_before_slow_context(self.icao, 21.0)

        self.assertFalse(receipt["advanced"])
        self.assertEqual(st["day_max"], 21.0)
        save_state.assert_not_called()

    def test_saved_station_day_floor_is_applied_before_comparison(self):
        st = pm.state[self.icao]
        st["day_max"] = 19.0

        def apply_floor(_icao, _local_date):
            st["day_max"] = 22.0

        with patch.object(
            pm, "_apply_saved_day_max_floor_to_state", side_effect=apply_floor
        ), patch.object(pm, "save_day_state") as save_state:
            receipt = pm.persist_station_day_max_before_slow_context(self.icao, 21.0)

        self.assertFalse(receipt["advanced"])
        self.assertEqual(receipt["old_max"], 22.0)
        self.assertEqual(st["day_max"], 22.0)
        save_state.assert_not_called()


if __name__ == "__main__":
    unittest.main()
