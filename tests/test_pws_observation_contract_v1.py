from datetime import datetime, timezone

from core.pws_observation_contract_v1 import validate_pws_observation


NOW = datetime(2026, 9, 7, 16, 4, tzinfo=timezone.utc)


def check(observation, **kwargs):
    return validate_pws_observation(observation, station_id="TEST", airport_lat=32.0055,
                                    airport_lon=34.8854, now=NOW, **kwargs)


def valid(**kwargs):
    return {"stationID": "TEST", "lat": 32.006, "lon": 34.886,
            "obsTimeUtc": "2026-09-07T16:03:12Z", "metric": {"temp": 22}, **kwargs}


def test_actual_istanbul_observation_cannot_be_tel_aviv_support():
    observation = valid(stationID="IISTAN64", lat=41.21297, lon=28.725116, country="TR")
    result = validate_pws_observation(observation, station_id="IISTAN64", airport_lat=32.0055,
                                      airport_lon=34.8854, now=NOW)
    assert result["reason"] == "station_outside_airport_neighborhood"
    assert result["distance_km"] > 1100
    assert "temperature_c" not in result


def test_fresh_local_observation_is_not_rejected_for_temperature_disagreement():
    assert check(valid())["temperature_c"] == 22
    assert check(valid(metric={"temp": 35}))["status"] == "ACCEPTED"


def test_stale_future_wrong_identity_and_incomplete_payloads_fail_closed():
    for row in [None, [], "invalid", valid(stationID="OTHER"), valid(lat=None), valid(obsTimeUtc="bad"),
                valid(obsTimeUtc="2026-09-07T15:00:00Z"),
                valid(obsTimeUtc="2026-09-08T16:04:00Z"), valid(metric={"temp": float("nan")})]:
        assert check(row)["status"] == "REJECTED"


def test_exact_freshness_boundary_is_rejected():
    assert check(valid(obsTimeUtc="2026-09-07T15:49:00Z"))["status"] == "REJECTED"


def test_failed_refresh_clears_old_value_and_reports_failure():
    import ast
    import json
    from pathlib import Path
    source = Path(__file__).resolve().parents[1] / "polymeteo_unified.py"
    nodes = [n for n in ast.parse(source.read_text()).body
             if isinstance(n, ast.FunctionDef) and n.name in {"fetch_pws", "fetch_all_pws"}]
    events = []
    scope = dict(STATIONS={"TEST": {"pws_id": "TEST", "pws_api_key": "test", "lat": 32, "lon": 35}},
                 state={"TEST": {"pws_temp": 22, "pws_time": "old"}},
                 fetch=lambda *a, **kw: None, MINUTE_CYCLE_FETCH_TIMEOUT_SEC=1,
                 MINUTE_CYCLE_FETCH_RETRIES=0, PWS_ENABLED=True, bot_state={},
                 json=json, datetime=datetime, timezone=timezone,
                 validate_pws_observation=validate_pws_observation,
                 mark_source_attempt=lambda *a, **kw: None,
                 mark_source_failure=lambda *a, **kw: events.append("failure"),
                 mark_source_success=lambda *a, **kw: events.append("success"),
                 mark_source_partial=lambda *a, **kw: events.append("partial"),
                 save_day_state=lambda: None)
    scope["set_source_mode"] = lambda *a, **kw: None
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), scope)
    scope["fetch_all_pws"]()
    assert scope["state"]["TEST"]["pws_temp"] is None
    assert scope["state"]["TEST"]["pws_time"] is None
    assert events == ["failure"]
    events.clear()
    scope["STATIONS"] = {"TEST": {}}
    scope["state"]["TEST"]["pws_temp"] = 99
    scope["fetch_all_pws"]()
    assert scope["state"]["TEST"]["pws_temp"] is None
    assert not events


def test_executor_roster_has_no_istanbul_pws_attached_to_tel_aviv():
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).resolve().parents[1] / "polymeteo_unified.py").read_text())
    roster = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "STATIONS" for t in n.targets))
    llbg = next(v for k, v in zip(roster.keys, roster.values) if ast.literal_eval(k) == "LLBG")
    assert "pws_id" not in {ast.literal_eval(k) for k in llbg.keys}
