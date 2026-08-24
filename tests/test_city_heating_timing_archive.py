from scripts.build_city_heating_timing_archive import build_archive, deduplicate_jumps


def _row(maximum, observed, captured, *, role="current_yes"):
    return {
        "schema_version": "station_max_jump_forward_observation_v1",
        "role": role,
        "station": "OEJN",
        "city": "Jeddah",
        "local_date": "2026-08-20",
        "market_unit": "C",
        "new_max_native": maximum,
        "trigger_observed_at_utc": observed,
        "trigger_captured_at_utc": captured,
        "quote_captured_at_utc": captured,
    }


def test_archive_deduplicates_roles_and_detects_late_resumption():
    rows = [
        _row(37, "2026-08-20T07:26:00Z", "2026-08-20T07:29:00Z"),
        _row(37, "2026-08-20T07:26:00Z", "2026-08-20T07:30:00Z"),
        _row(38, "2026-08-20T08:06:00Z", "2026-08-20T08:12:00Z"),
        _row(39, "2026-08-20T12:06:00Z", "2026-08-20T12:07:00Z"),
    ]

    assert len(deduplicate_jumps(rows)) == 3
    archive = build_archive(rows)
    assert archive["safety"]["decision_influence"] is False
    assert archive["coverage"] == {
        "station_count": 1,
        "station_days": 1,
        "multi_jump_station_days": 1,
        "retained_unique_jumps": 3,
        "first_local_date": "2026-08-20",
        "last_local_date": "2026-08-20",
    }
    day = archive["station_days"][0]
    assert day["interval_minutes"] == [40.0, 240.0]
    assert day["daytime_interval_minutes"] == [40.0, 240.0]
    assert day["late_resumption_120m"] is True
    assert day["points"][0]["observed_local"].startswith("2026-08-20T10:26")


def test_non_current_role_is_not_a_second_temperature_jump():
    rows = [
        _row(38, "2026-08-20T08:06:00Z", "2026-08-20T08:12:00Z"),
        _row(
            38,
            "2026-08-20T08:06:00Z",
            "2026-08-20T08:12:00Z",
            role="higher_step_1_yes",
        ),
    ]
    # load_jump_rows performs role filtering. Direct archive construction still
    # deduplicates identical station/date/max evidence and cannot double count it.
    assert build_archive(rows)["coverage"]["retained_unique_jumps"] == 1
