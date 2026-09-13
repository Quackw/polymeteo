import pytest
from core.airport_api_weather_fields_v1 import awc_fields,nws_fields,raw_fields
from core.heating_weather_inputs_v1 import normalize
from core.weather_market_source_contract import _current_wsss_observation,_parse_utc

@pytest.mark.parametrize('station',['WSSS','EFHK','EHAM','LTFM','KAUS','KHOU','KORD','KSEA','KATL'])
def test_each_active_airport_receives_own_report(station):
    s=dict(date='2026-09-09',last_good_metar={'icao':station,'raw':f'{station} 091300Z 11007KT 31/25','obs_dt':'2026-09-09T13:00:00Z','temp_c':31,'wind_kt':7,'dewpoint_c':25,'cloud_cover_category':'BKN','phenomena':[]},last_good_metar_source='metar_noaa_fast_batch',last_good_metar_first_seen_status='PROVEN',last_good_metar_first_seen_at='2026-09-09T13:01:00Z',last_good_metar_observation_id='id')
    now='2026-09-09T13:02:00Z';c=_current_wsss_observation(s,{},station,s['date'],_parse_utc(now),context_only=True)
    assert normalize(c,{},station,now)['weather_context_ready']
    s['last_good_metar']['icao']='XXXX'
    assert _current_wsss_observation(s,{},station,s['date'],_parse_utc(now),context_only=True) is None


def test_awc_preserves_actual_weather_not_tempo_forecast():
    r=awc_fields(dict(rawOb='EFHK 091650Z 21005KT 9999 SCT006 BKN019 15/15 Q0999 TEMPO 7000 -RA BKN006',dewp=15,wspd=5,wdir=210))
    assert r['phenomena']==[]
    assert r['cloud_layers']==['SCT006','BKN019']
    assert r['wind_speed_knots']==5


def test_nws_preserves_units_and_missing_weather():
    p=dict(windSpeed={'value':18.52,'unitCode':'wmoUnit:km_h'},dewpoint={'value':20,'unitCode':'wmoUnit:degC'},cloudLayers=[{'amount':'SCT','base':{'value':1000}}],presentWeather=[])
    r=nws_fields(p)
    assert r['wind_speed_knots']==pytest.approx(10)
    assert r['dewpoint_c']==20 and r['cloud_cover_category']=='SCT'
    assert r['phenomena']==[]
    assert nws_fields({})['phenomena'] is None
    p['windSpeed']['unitCode']='unknown'
    assert nws_fields(p)['wind_speed_knots'] is None


def test_hko_uses_official_temperature_humidity_rain_clocks():
    rows=[dict(station='HKO',source='hko_regional_weather',observation_utc='2026-09-09T13:00:00Z',received_at_utc='2026-09-09T13:01:00Z',temperature_c=29.2,relative_humidity_pct=85),dict(station='HKO',source='hko_hourly_rainfall_RF023',observation_utc='2026-09-09T12:00:00Z',received_at_utc='2026-09-09T13:01:00Z',rainfall_last_hour_mm=0)]
    h=normalize(None,dict(station='VHHH',wind_speed_knots=10,observation_utc='2026-09-09T13:00:00Z',source_first_seen_at_utc='2026-09-09T13:01:00Z'),'HKO','2026-09-09T13:02:00Z',additional=rows)
    assert h['usable_values']['temperature_c']==29.2
    assert h['usable_values']['relative_humidity_pct']==85
    assert h['fields']['rainfall_last_hour_mm']['status']=='STALE'
    assert h['usable_values']['wind_speed_knots'] is None
    assert not h['settlement_authority']


def test_health_always_audits_ten_local_dates_not_tomorrow():
    from core.heating_weather_inputs_v1 import active_city_health
    r=active_city_health([], '2026-09-09T17:00:00Z')
    assert len(r['rows'])==10
    days={x['station']:x['local_date'] for x in r['rows']}
    assert days['HKO']=='2026-09-10' and days['KATL']=='2026-09-09'
    assert all(x['status']=='CURRENT_DAY_EVENT_MISSING_OR_DUPLICATE' for x in r['rows'])


def test_final_mass_uses_same_fahrenheit_serialization_tolerance_as_passport():
    from core.final_bucket_probability_contract_v1 import distribution
    s=dict(status='available',interval_topology='complete',rows=[dict(bucket_label='94',probability=.96667730),dict(bucket_label='96+',probability=.03332011)])
    assert distribution(s,mass_tolerance=.001)['status']=='AVAILABLE_RESEARCH'
    assert distribution(dict(s,interval_topology='partial'),mass_tolerance=.001)['status']=='UNAVAILABLE'


def test_shared_awc_request_keeps_non_us_context_out_of_us_maxima(monkeypatch):
    from work import capture_us_official_sources as collector
    calls=[]
    def request(url,timeout):
        calls.append(url)
        if 'aviationweather' in url:
            assert all(s in url for s in ['WSSS','EFHK','EHAM','LTFM','KATL'])
            return [dict(icaoId='WSSS',obsTime=1788975000,temp=29,rawOb='WSSS 091730Z 11007KT 29/25'),dict(icaoId='KATL',obsTime=1788976320,temp=31,rawOb='KATL 091752Z 06005KT 31/18')]
        assert '/KATL/' in url
        return {'properties':{}}
    monkeypatch.setattr(collector,'request_json',request)
    result,errors=collector.fetch_sources(['KATL'],1)
    contexts=result.pop('_airport_context')
    assert set(result)=={'KATL'} and set(contexts)=={'WSSS'}
    assert len(calls)==2
