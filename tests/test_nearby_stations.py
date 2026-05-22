from unittest import TestCase

from db.nearby_stations import AIRPORTS
from db.stations_db import get_by_icao, get_station


class NearbyStationsTests(TestCase):
    def test_wellington_nearby_airport_is_configured(self):
        cfg = AIRPORTS["NZWN"]

        self.assertTrue(cfg["name"].startswith("Wellington"))
        self.assertEqual(cfg["lat"], -41.3272)
        self.assertEqual(cfg["lon"], 174.8053)
        self.assertGreaterEqual(cfg["radius_deg"], 2.0)

    def test_wellington_station_db_lookup_is_configured(self):
        city, cfg = get_by_icao("NZWN")

        self.assertEqual(city, "Wellington")
        self.assertEqual(cfg["timezone"], "Pacific/Auckland")
        self.assertEqual(cfg["resolution_source"], "Weather Underground daily history / NZWN")
        self.assertEqual(get_station("wellington")[0], "Wellington")

    def test_busan_nearby_airport_is_configured(self):
        cfg = AIRPORTS["RKPK"]

        self.assertTrue(cfg["name"].startswith("Busan"))
        self.assertEqual(cfg["lat"], 35.1795)
        self.assertEqual(cfg["lon"], 128.9382)
        self.assertGreaterEqual(cfg["radius_deg"], 1.0)

    def test_busan_station_db_lookup_is_configured(self):
        city, cfg = get_by_icao("RKPK")

        self.assertEqual(city, "Busan")
        self.assertEqual(cfg["timezone"], "Asia/Seoul")
        self.assertEqual(cfg["resolution_source"], "Weather Underground daily history / RKPK")
        self.assertEqual(get_station("busan")[0], "Busan")

    def test_hong_kong_hko_station_db_lookup_is_configured(self):
        cfg = AIRPORTS["HKO"]
        city, db_cfg = get_by_icao("HKO")

        self.assertTrue(cfg["name"].startswith("Hong Kong Observatory"))
        self.assertEqual(city, "Hong Kong")
        self.assertEqual(db_cfg["support_icao"], "VHHH")
        self.assertEqual(db_cfg["timezone"], "Asia/Hong_Kong")
        self.assertEqual(db_cfg["resolution_source"], "Hong Kong Observatory Daily Extract / Absolute Daily Max")
        self.assertEqual(get_station("hong kong")[0], "Hong Kong")

    def test_nyc_klga_station_db_lookup_is_configured(self):
        cfg = AIRPORTS["KLGA"]
        city, db_cfg = get_by_icao("KLGA")

        self.assertTrue(cfg["name"].startswith("NYC LaGuardia"))
        self.assertEqual(city, "New York")
        self.assertEqual(db_cfg["timezone"], "America/New_York")
        self.assertEqual(db_cfg["resolution_source"], "Weather Underground daily history / KLGA")
        self.assertEqual(get_station("new york")[0], "New York")

    def test_los_angeles_klax_station_db_lookup_is_configured(self):
        cfg = AIRPORTS["KLAX"]
        city, db_cfg = get_by_icao("KLAX")

        self.assertTrue(cfg["name"].startswith("Los Angeles LAX"))
        self.assertEqual(city, "Los Angeles")
        self.assertEqual(db_cfg["timezone"], "America/Los_Angeles")
        self.assertEqual(db_cfg["resolution_source"], "Weather Underground daily history / KLAX")
        self.assertEqual(get_station("los angeles")[0], "Los Angeles")

    def test_seattle_ksea_station_db_lookup_is_configured(self):
        cfg = AIRPORTS["KSEA"]
        city, db_cfg = get_by_icao("KSEA")

        self.assertTrue(cfg["name"].startswith("Seattle Sea-Tac"))
        self.assertEqual(city, "Seattle")
        self.assertEqual(db_cfg["timezone"], "America/Los_Angeles")
        self.assertEqual(db_cfg["resolution_source"], "Weather Underground daily history / KSEA")
        self.assertEqual(get_station("seattle")[0], "Seattle")

    def test_shenzhen_zgsz_station_db_lookup_is_configured(self):
        cfg = AIRPORTS["ZGSZ"]
        city, db_cfg = get_by_icao("ZGSZ")

        self.assertTrue(cfg["name"].startswith("Shenzhen"))
        self.assertEqual(city, "Shenzhen")
        self.assertEqual(db_cfg["timezone"], "Asia/Shanghai")
        self.assertEqual(db_cfg["resolution_source"], "Weather Underground daily history / ZGSZ")
        self.assertEqual(get_station("shenzhen")[0], "Shenzhen")
