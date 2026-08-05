import unittest

import scripts.open_meteo_previous_runs_backfill as backfill


class OpenMeteoPreviousRunsBackfillTests(unittest.TestCase):
    def test_americas_shadow_stations_have_previous_run_coordinates(self):
        for station in (
            "KLGA",
            "KLAX",
            "KSEA",
            "KAUS",
            "KDAL",
            "KATL",
            "KHOU",
            "KORD",
            "KMIA",
            "CYYZ",
            "KBKF",
            "KSFO",
            "LIMC",
            "ZUUU",
        ):
            with self.subTest(station=station):
                self.assertIn(station, backfill.STATION_PROFILES)
                self.assertIn(station, backfill.STATION_COORDS)
                self.assertIn("lat", backfill.STATION_COORDS[station])
                self.assertIn("lon", backfill.STATION_COORDS[station])
                self.assertIn("tz", backfill.STATION_COORDS[station])

    def test_runtime_warning_tail_stations_have_previous_run_coordinates(self):
        for station in ("OPKC", "RPLL", "WMKK", "WSSS", "ZBAA", "ZGGG", "ZSQD", "ZUCK"):
            with self.subTest(station=station):
                self.assertIn(station, backfill.STATION_PROFILES)
                self.assertIn(station, backfill.STATION_COORDS)
                self.assertIn("lat", backfill.STATION_COORDS[station])
                self.assertIn("lon", backfill.STATION_COORDS[station])
                self.assertIn("tz", backfill.STATION_COORDS[station])


if __name__ == "__main__":
    unittest.main()
