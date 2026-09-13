from work.replay_source_day_max_guard_v1 import adapt

def fixture():
    return {'generated':'2026-09-07T23:00:00Z','event':{'icao':'KSEA','local_date':'2026-09-07',
      'probability_surface':{'conditioning_floor_c':23},'weather':{
      'wu_intraday_settlement_station_observation':{'timezone':'America/Los_Angeles'},
      'aviation_context':{'source':'nws','station_day_high_water_evidence':{
      'station':'KSEA','retained_station_day_high_water_c':23,
      'high_water_observation_utc':'2026-09-07T00:00:00Z',
      'high_water_first_seen_at_utc':'2026-09-07T01:00:00Z',
      'high_water_source_observation_id':'sample','high_water_first_seen_status':'PROVEN'}}}}}
def test_real_field_mapping_rejects_previous_local_day():
    assert adapt(fixture())['status']=='REJECTED_MAX_IDENTITY_OR_CLOCK'
def test_missing_max_clock_not_replaced_by_current_clock():
    r=fixture();h=r['event']['weather']['aviation_context']['station_day_high_water_evidence'];del h['high_water_observation_utc']
    r['event']['weather']['source_observed_at_utc']='2026-09-07T22:00:00Z'
    assert adapt(r)['status']=='UNPROVEN_MAX_PROVENANCE'
def test_valid_old_high_is_operational_not_settlement():
    r=fixture();h=r['event']['weather']['aviation_context']['station_day_high_water_evidence'];h['high_water_observation_utc']='2026-09-07T08:00:00Z';h['high_water_first_seen_at_utc']='2026-09-07T08:02:00Z'
    result=adapt(r);assert result['status']=='ACCEPTED_OPERATIONAL_ONLY' and result['settlement_floor'] is None
