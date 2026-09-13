import hashlib,json
from core.operational_max_collector_adapter_v1 import apply

def test_unresolved_maximum_blocks_and_keeps_evidence():
 raw='KSEA 111053Z 18/11'
 e=dict(kind='raw_metar',payload={'raw':raw,'source':'NOAA'},observation_id=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest(),received_at='2026-09-11T11:00:00Z')
 c=dict(market_reference_source='accumulated_noaa_metar',date_aligned=True,market_temperature_unit='C')
 r=dict(icao='KSEA',local_date='2026-09-11',weather_facts={'weather_snapshot_utc':'2026-09-11T11:01:00Z','_verified_operational_candidates':[e],'market_source_contract_v10':c})
 s=apply([r],{}, {'KSEA|2026-09-11':23},timezones={'KSEA':'America/Los_Angeles'},convert=lambda x,u:x,classify=lambda value,**kw:dict(value=value,**kw))
 assert c['date_aligned'] is False and c['market_reference_max_c'] is None
 assert c['operational_running_daily_max_c']==18
 assert s['KSEA|2026-09-11']['evidence']
 assert '_verified_operational_candidates' not in r['weather_facts']

def test_non_metar_settlement_is_not_replaced():
 for source in ['wu_daily','hko_regional_weather_running_max']:
  c={'market_reference_source':source,'market_reference_max_c':23}
  apply([{'weather_facts':{'market_source_contract_v10':c}}],{}, {},timezones={},convert=None,classify=None)
  assert c['market_reference_max_c']==23
