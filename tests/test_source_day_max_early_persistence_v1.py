import copy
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
