from work.build_ten_city_training_table_v1 import canonical_family

def test_known_names_are_same_provider():
    assert canonical_family('NOAA_WRH')==canonical_family('noaa_wrh_timeseries')
    assert canonical_family('HKO')==canonical_family('hko_daily_extract')

def test_distinct_and_unknown_providers_not_promoted():
    assert canonical_family('WU')!=canonical_family('NOAA_WRH')
    assert canonical_family('metar')!=canonical_family('NOAA_WRH')
    assert canonical_family(None) is None

def test_alias_repair_retains_final_station_gates():
    from tests.test_ten_city_training_table_v1 import sample
    from work.build_ten_city_training_table_v1 import build
    d=sample();d['captures'][0]['events'][0]['settlement_contract']={'official_source_family':'NOAA_WRH'}
    p=dict(status='PROVEN',source_finalized=True,station_aligned=True,date_aligned=True,station='KORD',
        market_date='2026-09-09',settlement_source_identity_status='PROVEN',collected_at_utc='2026-09-10T12:00:00Z',
        official_daily_max_c=25,source_payload_sha256='b'*64,source_url='https://example.test/source',official_source_family='noaa_wrh_timeseries')
    d['outcomes']=[dict(received='2026-09-10T13:00:00Z',passports={'KORD|2026-09-09':p})]
    assert build(d)[0]['training_eligible']
    p['station']='KHOU';assert not build(d)[0]['training_eligible']
