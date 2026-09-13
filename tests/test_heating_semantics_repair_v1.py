from core.heating_weather_inputs_v1 import normalize, metar_fields
from core.final_bucket_probability_contract_v1 import distribution, require_final_probability
import pytest


def current():
    return dict(station='WSSS', source='metar', observation_utc='2026-09-09T05:00:00Z',
                received_at_utc='2026-09-09T05:01:49Z', temperature_c=32,
                wind_speed_knots=7, cloud_cover_category='BKN', phenomena=[], cloud_layers=['FEW018','BKN300'])


def test_old_context_does_not_borrow_temperature_clock():
    c=current();c.pop('wind_speed_knots');c.pop('cloud_cover_category');c.pop('phenomena')
    legacy=dict(station='WSSS', observation_utc='2026-09-09T03:30:00Z', source_first_seen_at_utc='2026-09-09T03:31:00Z', wind_speed_knots=9, cloud_cover_category='BKN',phenomena=[])
    r=normalize(c,legacy,'WSSS','2026-09-09T05:02:43Z')
    assert r['usable_values']['temperature_c']==32
    assert r['fields']['wind_speed_knots']['status']=='STALE'
    assert r['usable_values']['wind_speed_knots'] is None
    assert not r['weather_context_ready']


def test_new_metar_context_replaces_old_without_changing_maximum():
    r=normalize(current(),{},'WSSS','2026-09-09T05:02:43Z')
    assert r['weather_context_ready']
    assert r['fields']['wind_speed_knots']['age_seconds']==163
    assert r['usable_values']['cloud_layers']==['FEW018','BKN300']
    assert not r['settlement_authority']


@pytest.mark.parametrize('change,status', [({'station':'VHHH'},'STATION_MISMATCH'),({'received_at_utc':'2026-09-09T06:00:00Z'},'CLOCK_UNPROVEN'),({'observation_utc':'2026-09-09T05:00:00'},'CLOCK_UNPROVEN'),({'wind_speed_knots':float('nan')},'INVALID_VALUE')])
def test_reject_bad_weather(change,status):
    c=current();c.update(change)
    r=normalize(c,{},'WSSS','2026-09-09T05:02:43Z')
    assert r['fields']['wind_speed_knots']['status']==status
    assert r['usable_values']['wind_speed_knots'] is None


def test_missing_phenomena_is_not_no_rain():
    c=current();c.pop('phenomena')
    assert normalize(c,{},'WSSS','2026-09-09T05:02:43Z')['usable_values']['phenomena'] is None
    assert metar_fields({'wind_dir':'VRB'})['wind_direction_deg'] is None


def test_final_bucket_complement_is_not_next_reached():
    s=dict(status='available',interval_topology='complete',rows=[dict(bucket_label='32',probability=.43),dict(bucket_label='33',probability=.57)])
    r=distribution(s)
    assert r['rows'][0]['no_probability']==pytest.approx(.57)
    assert not r['calibration_validated']
    with pytest.raises(ValueError,match='TARGET_MISMATCH'):
        require_final_probability(dict(probability_target='NEXT_REACHED',calibrated_p_next=.98))
    assert require_final_probability(dict(probability_target='FINAL_BUCKET',final_bucket_probability=.43))==.43


@pytest.mark.parametrize('probs',[[.6,.6],[float('nan'),.2],[-.1,1.1]])
def test_invalid_distribution(probs):
    assert distribution(dict(status='available',interval_topology='complete',rows=[dict(bucket_label=str(i),probability=p) for i,p in enumerate(probs)]))['status']=='UNAVAILABLE'


def test_detailed_same_station_report_keeps_own_clock():
    c=current();c['observation_utc']='2026-09-09T05:10:00Z';c['received_at_utc']='2026-09-09T05:11:00Z'
    for name in ['cloud_cover_category','wind_speed_knots','phenomena']:c.pop(name)
    r=normalize(c,{},'WSSS','2026-09-09T05:12:00Z',additional=current())
    assert r['fields']['temperature_c']['age_seconds']==120
    assert r['fields']['wind_speed_knots']['age_seconds']==720
    assert r['weather_context_ready']


def test_raw_metar_clock_corrects_rounded_hour_and_checks_station():
    from core.heating_weather_inputs_v1 import metar_observation_clock, clock
    m={'raw':'KATL 091652Z 06007KT 10SM 29/18 A3027','obs_dt':'2026-09-09T17:00:00Z'}
    assert metar_observation_clock(m,'KATL',clock('2026-09-09T16:54:32Z')).isoformat()=='2026-09-09T16:52:00+00:00'
    assert metar_observation_clock(m,'KSEA',clock('2026-09-09T16:54:32Z')) is None
    assert metar_observation_clock(m,'KATL',clock('2026-09-09T16:51:00Z')) is None


def test_raw_metar_clock_handles_month_rollover():
    from core.heating_weather_inputs_v1 import metar_observation_clock, clock
    assert metar_observation_clock({'raw':'WSSS 312350Z 29/25'},'WSSS',clock('2026-09-01T00:01:00Z')).isoformat()=='2026-08-31T23:50:00+00:00'


def test_existing_checkwx_is_context_only_not_authoritative_current():
    from core.weather_market_source_contract import _current_wsss_observation, _parse_utc
    s=dict(date='2026-09-09',last_good_metar={'icao':'WSSS','raw':'WSSS 091300Z 11007KT 31/25','obs_dt':'2026-09-09T13:00:00Z','temp_c':31},last_good_metar_source='metar_checkwx',last_good_metar_first_seen_status='PROVEN',last_good_metar_first_seen_at='2026-09-09T13:01:00Z',last_good_metar_observation_id='id')
    args=(s,{},'WSSS','2026-09-09',_parse_utc('2026-09-09T13:02:00Z'))
    assert _current_wsss_observation(*args) is None
    assert _current_wsss_observation(*args,context_only=True)['source']=='checkwx_metar'
