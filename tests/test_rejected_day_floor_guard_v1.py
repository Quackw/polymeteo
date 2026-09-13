import json
from pathlib import Path
from core.rejected_day_floor_guard_v1 import check_floor

def test_retained_real_city_cases():
    events=json.loads(Path('outputs/source_response_chain_20260911/two_cities.json').read_text())['events']
    for e in events:
        if e['local_date']!='2026-09-11':continue
        w=e['weather'];r=check_floor(w['running_daily_max_c'],source=w['source'],station=e['icao'],day=e['local_date'],evidence=w['aviation_context']['station_day_high_water_evidence'])
        assert r['floor_c']==(None if e['icao']=='CYYZ' else 17)

def test_different_valid_maximum_is_not_removed():
    evidence=dict(station='CYYZ',local_date='2026-09-11',status='NO_EVIDENCE',reason='aviation_observation_local_date_mismatch',observation_local_date='2026-09-10',retained_station_day_high_water_c=None,source_reported_running_daily_max_c=18)
    assert check_floor(19,source='accumulated_noaa_metar',station='CYYZ',day='2026-09-11',evidence=evidence)['floor_c']==19


def test_today_night_max_survives_daytime_cooling():
    evidence=dict(station='CYYZ',local_date='2026-09-11',status='PROVEN',observation_local_date='2026-09-11',retained_station_day_high_water_c=18,source_reported_running_daily_max_c=18,raw_current_temp_c=15)
    assert check_floor(18,source='accumulated_noaa_metar',station='CYYZ',day='2026-09-11',evidence=evidence)['floor_c']==18
