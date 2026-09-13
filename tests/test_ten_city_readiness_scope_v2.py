import json
import pytest
from work.run_ten_city_readiness_v1 import utc, active_scope

def test_missing_and_naive_timestamps_are_explicit_invalid_inputs():
    for value in (None, '', '2026-09-11T12:00:00'):
        with pytest.raises(ValueError): utc(value)

def test_scope_comes_from_production_policy(tmp_path):
    (tmp_path/'config').mkdir()
    stations=['WSSS','EFHK','EHAM','LTFM','HKO','KAUS','KHOU','KORD','KSEA','KATL']
    (tmp_path/'config/paper_city_scope_v1.json').write_text(json.dumps(dict(
        schema_version='paper_city_scope_v1',active_stations=stations,live_orders_allowed=False)))
    actual,digest=active_scope(tmp_path)
    assert actual==stations and len(digest)==64
