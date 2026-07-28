from forecast.source_passports import (
    regime_priority_models,
    source_passport_for_station,
    source_weight_multipliers,
    station_region,
)


def test_station_region_overrides_key_markets():
    assert station_region("LFPB") == "europe"
    assert station_region("RKSI") == "korea"
    assert station_region("ZSPD") == "china"
    assert station_region("ZSQD") == "china"
    assert station_region("KLGA") == "us"
    assert station_region("KATL") == "us"
    assert station_region("KHOU") == "us"
    assert station_region("KORD") == "us"
    assert station_region("KMIA") == "us"
    assert station_region("RCSS") == "east_asia"


def test_paris_passport_is_actual_first_and_lfpb_specific():
    passport = source_passport_for_station("LFPB")
    assert passport.region == "europe"
    assert "LFPB official station/METAR" in passport.actual_sources
    assert "ecmwf_ifs025" in passport.required_forecast_models
    assert "arome_france" in passport.open_meteo_expansion_models
    assert "meteoblue_multimodel" in passport.commercial_sanity_sources
    assert passport.source_policy == "actual_first_then_model_then_market"


def test_asia_passports_prioritize_regional_models():
    seoul = source_passport_for_station("RKSI")
    shanghai = source_passport_for_station("ZSPD")
    qingdao = source_passport_for_station("ZSQD")
    chengdu = source_passport_for_station("ZUUU")
    taipei = source_passport_for_station("RCSS")
    assert "kma_ldps" in seoul.required_forecast_models
    assert "jma_msm" in seoul.open_meteo_expansion_models
    assert "cma_grapes_global" in shanghai.required_forecast_models
    assert "cma_grapes_global" in qingdao.required_forecast_models
    assert "WU Qingdao Jiaodong closeout" in qingdao.actual_sources
    assert chengdu.region == "china"
    assert "WU Chengdu Shuangliu closeout" in chengdu.actual_sources
    assert taipei.region == "east_asia"
    assert "WU Taipei Songshan closeout" in taipei.actual_sources


def test_pearl_river_actual_sources_do_not_mix_settlement_roles():
    hko = source_passport_for_station("HKO")
    vhhh = source_passport_for_station("VHHH")
    guangzhou = source_passport_for_station("ZGGG")
    shenzhen = source_passport_for_station("ZGSZ")

    assert "HKO official actual/Daily Extract" in hko.actual_sources
    assert "VHHH nearby aviation reference only" in hko.actual_sources
    assert "VHHH METAR nearby aviation reference" in vhhh.actual_sources
    assert "HKO official actual" not in vhhh.actual_sources
    assert "ZGGG named-source closeout" in guangzhou.actual_sources
    assert "WU Shenzhen Baoan closeout" in shenzhen.actual_sources


def test_regime_weight_multipliers_boost_relevant_models():
    multipliers = source_weight_multipliers("KLGA", "fast_warm_breakout")
    assert multipliers["hrrr"] >= 1.15
    assert multipliers["rap"] >= 1.15
    assert multipliers["meteoblue_multimodel"] <= 1.0
    assert "hrrr" in regime_priority_models("fast_warm_breakout")


def test_atlanta_passport_is_us_actual_first():
    passport = source_passport_for_station("KATL")
    assert passport.region == "us"
    assert "KATL METAR/WU intraday actual" in passport.actual_sources
    assert "hrrr" in passport.open_meteo_expansion_models
    assert "nbm" in passport.open_meteo_expansion_models


def test_new_us_shadow_passports_are_actual_first():
    for station, source_hint in (
        ("KHOU", "WU Houston Hobby closeout"),
        ("KORD", "WU Chicago O'Hare closeout"),
        ("KMIA", "WU Miami International closeout"),
    ):
        passport = source_passport_for_station(station)
        assert passport.region == "us"
        assert source_hint in passport.actual_sources
        assert "hrrr" in passport.open_meteo_expansion_models
        assert "nbm" in passport.open_meteo_expansion_models
