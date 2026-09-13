from work.record_ten_city_weather_validation_v2 import enrich

def test_exact_contract_and_future_curve():
 e={'icao':'KORD','local_date':'2026-09-09','event_slug':'e','capture_generation_id':'g','captured_at_utc':'2026-09-09T20:00:00Z'}
 c={'icao':'KORD','local_date':e['local_date'],'contract_fetched_at_utc':'2026-09-09T19:00:00Z','polymarket_resolution_family':'NOAA_WRH','event_slug':'e','settlement_identity_ready':True,'settlement_identity_status':'MATCH'}
 b={'event_slug':'e','capture_generation_id':'g','event_source_contract_match_status':'EXACT_MATCH','event_source_contract':c}
 f={'station':'KORD','local_date':e['local_date'],'available_at_utc':'2026-09-09T20:01:00Z','curve':[{'received_at_utc':'2026-09-09T19:00:00Z'}]}
 r=enrich([e],{'rows':[c,c]},{'rows':[f]},{'ladder':'a','forecast':'b'})[0]
 assert r['settlement_contract']['official_source_family']=='NOAA_WRH'
 assert r['hourly_forecast_evidence'][0]['status']=='UNAVAILABLE_AT_CUTOFF'
 c['event_slug']='other'
 assert enrich([dict(e)],{'rows':[c]}, {'rows':[]},{'ladder':'a','forecast':'b'})[0]['settlement_contract_evidence']['status']=='MISSING_OR_AMBIGUOUS'
