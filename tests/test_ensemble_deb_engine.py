from forecast.ensemble_deb_engine import blend_forecasts_deb, collapse_model_families


def test_collapse_model_families_keeps_highest_priority_member():
    collapsed = collapse_model_families({"ICON": 20.0, "ICON-D2": 21.0, "GFS": 19.0})

    assert collapsed == {"ICON-D2": 21.0, "GFS": 19.0}


def test_deb_blend_weights_lower_mae_more_heavily():
    blend = blend_forecasts_deb(
        {"GFS": 20.0, "ECMWF": 24.0},
        error_stats={
            "gfs": {"mae_c": 2.0, "sample_size": 10},
            "ecmwf": {"mae_c": 0.5, "sample_size": 10},
        },
    )

    assert blend.status == "weighted_by_recent_error"
    assert blend.blended_tmax_c is not None
    assert blend.blended_tmax_c > 22.0
    assert blend.weights[0].source == "ECMWF"
