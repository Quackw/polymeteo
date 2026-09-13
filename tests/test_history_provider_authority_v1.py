import pytest
from core.weather_market_source_contract import build_weather_market_source_contract

@pytest.mark.parametrize('station',['LTAC','LFPB','FACT','KAUS','KSEA'])
@pytest.mark.parametrize('provider',['NOAA_WRH','WU'])
def test_wu_history_does_not_become_another_providers_maximum(station,provider):
 day='2026-09-12';slug='test-'+station
 target=dict(icao=station,local_date=day,market_unit='C',event_slug=slug,event_source_contract_required=True,event_source_contract=dict(icao=station,local_date=day,event_slug=slug,polymarket_resolution_family=provider,settlement_identity_ready=True,settlement_identity_status='MATCH',contract_hash='testhash'))
 history=dict(target_local_date=day,source_summary_max_c=32,finalized=True,source_url='https://www.wunderground.com/history/daily/'+station,confirm_status='confirmed')
 result=build_weather_market_source_contract(target,{'last_wu_history_confirm':history},{'date_aligned':True,'current_temp_c':24,'observed_max_c':25},interval_market_unit={'low':31.5,'high':32.5},captured_at_utc='2026-09-12T17:30:00Z')
 assert result['source_provenance']['wu_daily_history_confirm']==history
 if provider=='WU':
  assert result['official_history_running_daily_max_c']==32
  assert result['official_history_finalized'] is True
 else:
  assert result['official_history_running_daily_max_c'] is None
  assert result['official_history_finalized'] is False
  assert result['official_history_confirm_status']=='history_provider_does_not_match_event_contract'
