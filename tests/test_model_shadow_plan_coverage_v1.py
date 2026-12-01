from analysis.model_shadow_plan_coverage_v1 import audit_model_plan_coverage


def test_mpmg_omission_is_visible_and_never_defaulted() -> None:
    result = audit_model_plan_coverage(
        {"LTAC", "MPMG"},
        {
            "ifs": {"stations": [{"icao": "LTAC"}]},
            "aifs": {"stations": ["LTAC"]},
        },
    )
    assert result["status"] == "BROKEN"
    assert result["missing_required_stations"] == ["MPMG"]
    assert result["safety"]["decision_influence"] is False


def test_complete_explicit_plans_are_proven() -> None:
    result = audit_model_plan_coverage(
        {"LTAC", "MPMG"},
        {
            "ifs": {"stations": [{"icao": "LTAC"}, {"icao": "MPMG"}]},
            "aifs": {"targets": [{"station": "MPMG"}, {"station": "LTAC"}]},
        },
    )
    assert result["status"] == "PROVEN"
    assert result["missing_required_stations"] == []
