from forecast.ensemble_registry import (
    coverage_status,
    expected_active_models,
    missing_expected_models,
    source_passport_summary,
)
from scripts.polymeteo_2_0_ensemble_registry import build_registry_rows


def test_expected_active_models_include_regional_only_where_needed():
    assert expected_active_models("EHAM") == [
        "gfs_seamless",
        "ecmwf_ifs025",
        "icon_seamless",
    ]
    assert expected_active_models("RJTT") == [
        "gfs_seamless",
        "ecmwf_ifs025",
        "icon_seamless",
        "jma_msm",
    ]
    assert expected_active_models("ZSPD") == [
        "gfs_seamless",
        "ecmwf_ifs025",
        "icon_seamless",
        "cma_grapes_global",
    ]
    assert expected_active_models("ZSQD") == [
        "gfs_seamless",
        "ecmwf_ifs025",
        "icon_seamless",
        "cma_grapes_global",
    ]
    assert expected_active_models("RKSI") == [
        "gfs_seamless",
        "ecmwf_ifs025",
        "icon_seamless",
        "kma_ldps",
    ]


def test_coverage_status_and_missing_models():
    observed = ["gfs_seamless", "ecmwf_ifs025"]
    assert coverage_status("EHAM", observed) == "partial"
    assert missing_expected_models("EHAM", observed) == ["icon_seamless"]
    assert coverage_status("EHAM", ["gfs_seamless", "ecmwf_ifs025", "icon_seamless"]) == "complete"
    assert coverage_status("EHAM", []) == "empty"


def test_build_registry_rows_from_snapshots():
    rows = build_registry_rows(
        [
            {
                "timestamp_utc": "2026-05-08T00:00:00+00:00",
                "local_date": "2026-05-08",
                "icao": "ZSPD",
                "city": "Shanghai",
                "models": {
                    "maxes": {
                        "gfs_seamless": 18.5,
                        "ecmwf_ifs025": 18.7,
                        "icon_seamless": 18.1,
                        "cma_grapes_global": 18.2,
                    }
                },
            }
        ]
    )
    assert len(rows) == 1
    assert rows[0]["icao"] == "ZSPD"
    assert rows[0]["coverage_status"] == "complete"
    assert rows[0]["observed_active_count"] == 4
    assert rows[0]["missing_expected_models"] == ""
    assert rows[0]["source_passport_region"] == "china"
    assert "meteoblue_multimodel" in rows[0]["commercial_sanity_sources"]


def test_source_passport_summary_exposes_expansion_contract():
    summary = source_passport_summary("LFPB")
    assert summary["region"] == "europe"
    assert "arome_france" in summary["open_meteo_expansion_models"]
    assert "meteomatics_mix" in summary["commercial_sanity_sources"]
