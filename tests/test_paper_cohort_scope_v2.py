import pytest
from core.paper_cohort_scope_v2 import validate, entry_metadata, ZONES
from core.final_bucket_no_shadow_v1 import ZONES as OLD

STATIONS=['KAUS','HKO','LTFM','KSEA','LFPB','CYYZ','MMMX','FACT','ZGSZ','SBGR','LTAC']
def scope():return dict(schema_version='paper_city_scope_v1',live_orders_allowed=False,active_station_count=11,active_stations=list(STATIONS),revision='eleven_v2')
def test_new_eleven_and_old_ten_remain_valid():
 assert validate(scope())==STATIONS
 assert validate(dict(schema_version='paper_city_scope_v1',live_orders_allowed=False,active_stations=list(OLD)))==list(OLD)
 assert set(OLD)<=set(ZONES) # old-city positions keep timezone/settlement support
@pytest.mark.parametrize('patch',[{'active_station_count':10},{'active_station_count':True},{'active_stations':STATIONS[:-1]},{'active_stations':STATIONS[:-1]+['HKO']},{'active_stations':STATIONS[:-1]+['XXXX']},{'live_orders_allowed':True},{'active_station_count':0}])
def test_malformed_scope_fails_closed(patch):
 with pytest.raises(ValueError):validate({**scope(),**patch})
def test_metadata_cannot_mutate_scope():
 s=scope();m=entry_metadata(s);m['scope_stations_at_entry'].clear();assert len(s['active_stations'])==11
