from datetime import datetime, timezone

from scripts.polymeteo_2_0_herbie_probe import (
    DEFAULT_CITY_CODES,
    candidate_cycles,
    city_rows_from_probe,
    normalize_target_lon,
    parse_csv_ints,
    parse_csv_strings,
)


def test_candidate_cycles_uses_completed_six_hour_cycle():
    now = datetime(2026, 5, 8, 12, 30, tzinfo=timezone.utc)
    cycles = candidate_cycles(now, lookback=3, delay_hours=6)

    assert [cycle.hour for cycle in cycles] == [6, 0, 18]
    assert cycles[0].day == 8
    assert cycles[2].day == 7


def test_normalize_target_lon_matches_zero_to_360_grid():
    class Coord:
        def max(self):
            return 359.75

        def min(self):
            return 0.0

    assert normalize_target_lon(-3.7, Coord()) == 356.3
    assert normalize_target_lon(121.81, Coord()) == 121.81


def test_parse_csv_ints_ignores_empty_chunks():
    assert parse_csv_ints("6, 12,,24") == [6, 12, 24]


def test_default_city_codes_include_next_shadow_pilots():
    codes = parse_csv_strings(DEFAULT_CITY_CODES)
    assert {"EGLC", "EHAM", "ZSPD", "RJTT", "RKSI", "LTFM", "EPWA"}.issubset(codes)
    assert {"EDDM", "EFHK", "LEMD", "LFPB", "LLBG", "LTAC", "UUWW", "SBGR"}.issubset(codes)
    assert {
        "LIMC",
        "CYYZ",
        "NZWN",
        "OEJN",
        "OPKC",
        "RCSS",
        "FACT",
        "ZGSZ",
        "KBKF",
        "KDAL",
        "KATL",
        "KAUS",
        "KHOU",
        "KORD",
        "KSEA",
        "KSFO",
        "KLAX",
        "KLGA",
        "KMIA",
        "MMMX",
        "SAEZ",
        "HKO",
        "WSSS",
        "WMKK",
        "RPLL",
        "ZBAA",
        "ZHHH",
        "ZSQD",
        "ZUCK",
        "ZUUU",
    }.issubset(codes)


def test_city_rows_from_probe_repeats_metadata_for_pilot_cities():
    rows = city_rows_from_probe(
        {
            "status": "metadata_ok",
            "model_id": "gefs_c00_atmos25",
            "cycle_utc": "2026-05-08T06:00:00+00:00",
        },
        generated_at="2026-05-08T12:00:00+00:00",
        phase="metadata_probe",
        city_codes=["EGLC", "EHAM"],
    )

    assert [row["icao"] for row in rows] == ["EGLC", "EHAM"]
    assert rows[0]["city"] == "London"
    assert rows[1]["model_id"] == "gefs_c00_atmos25"
