import json

from regional_model_lab.collector import (
    PROVIDERS,
    last_good_history,
    provider_accepts_city,
)


def city(icao: str, lat: float, lon: float, region: str = "asia"):
    return {"icao": icao, "lat": lat, "lon": lon, "region": region}


def test_jma_scope_keeps_msm_domain_and_excludes_expected_outer_asia_gaps():
    spec = PROVIDERS["jma_seamless"]
    assert provider_accepts_city(spec, city("RJTT", 35.55, 139.78))
    assert provider_accepts_city(spec, city("RKPK", 35.18, 128.94))
    assert provider_accepts_city(spec, city("ZSPD", 31.14, 121.80))
    assert not provider_accepts_city(spec, city("WMKK", 2.75, 101.71))
    assert not provider_accepts_city(spec, city("OPKC", 24.91, 67.16))


def test_global_and_named_regions_keep_existing_selection():
    assert provider_accepts_city(
        PROVIDERS["ecmwf_ifs_global"], city("FACT", -33.97, 18.60, "other")
    )
    assert provider_accepts_city(
        PROVIDERS["dwd_icon_seamless"], city("EDDM", 48.37, 11.78, "europe")
    )
    assert not provider_accepts_city(
        PROVIDERS["dwd_icon_seamless"], city("RJTT", 35.55, 139.78)
    )


def test_last_good_history_rejects_partial_provider_snapshot(tmp_path):
    history = tmp_path / "history.jsonl"
    rows = [
        {"summary": {"forecast_rows": 400, "providers_ok": 5, "covered_city_count": 48}},
        {"summary": {"forecast_rows": 144, "providers_ok": 1, "covered_city_count": 48}},
    ]
    history.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    assert last_good_history(history) == rows[0]
