from scripts.polymeteo_2_0_model_readiness import (
    candidate_rows,
    dependency_group_ready,
    latest_city_model_rows,
    module_status,
)


def test_dependency_group_ready_requires_full_grib_stack():
    deps = {
        "herbie": True,
        "xarray": True,
        "cfgrib": True,
        "eccodes": True,
        "urllib3": True,
        "numpy": True,
        "pandas": True,
    }
    assert dependency_group_ready("herbie_xarray_grib", deps)

    deps["eccodes"] = False
    assert not dependency_group_ready("herbie_xarray_grib", deps)


def test_candidate_rows_prioritize_gefs_and_mark_blocked_without_dependencies():
    rows = candidate_rows(
        [
            {"module": "herbie", "available": False},
            {"module": "xarray", "available": False},
            {"module": "cfgrib", "available": False},
            {"module": "eccodes", "available": False},
            {"module": "urllib3", "available": False},
            {"module": "numpy", "available": False},
            {"module": "pandas", "available": False},
        ]
    )

    assert rows[0]["model_id"] == "gefs"
    gefs = next(row for row in rows if row["model_id"] == "gefs")
    assert gefs["dependency_ready"] is False
    assert gefs["recommendation"] == "blocked_or_later"


def test_candidate_rows_uses_import_ok_not_just_module_presence():
    rows = candidate_rows(
        [
            {"module": "herbie", "available": True, "import_ok": True},
            {"module": "xarray", "available": True, "import_ok": True},
            {"module": "cfgrib", "available": True, "import_ok": False},
            {"module": "eccodes", "available": True, "import_ok": True},
            {"module": "urllib3", "available": True, "import_ok": True},
            {"module": "numpy", "available": True, "import_ok": True},
            {"module": "pandas", "available": True, "import_ok": True},
        ]
    )

    gefs = next(row for row in rows if row["model_id"] == "gefs")
    assert gefs["dependency_ready"] is False


def test_module_status_reports_runtime_import_result():
    status = module_status("json")

    assert status["available"] is True
    assert status["import_ok"] is True
    assert "error" in status


def test_latest_city_model_rows_reads_current_model_values():
    rows = latest_city_model_rows(
        [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "timestamp_utc": "2026-05-08T00:00:00+00:00",
                "models": {"maxes": {"gfs_seamless": 19.0}},
            },
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "timestamp_utc": "2026-05-08T01:00:00+00:00",
                "models": {"maxes": {"gfs_seamless": 20.0, "cma_grapes_global": 19.5}},
            },
        ]
    )

    assert rows[0]["icao"] == "ZSPD"
    assert rows[0]["observed_count"] == 2
    assert rows[0]["model_values"]["gfs_seamless"] == 20.0
