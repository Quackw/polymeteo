from work.build_ten_city_training_table_v1 import build

def sample():
 e={'icao':'KORD','local_date':'2026-09-09','captured_at_utc':'2026-09-09T20:00:00Z','model':{'forecast_mean_c':25,'forecast_run_provenance':{'gfs':{'generated_at_utc':'2026-09-09T19:00:00Z'}}},'weather':{'heating_inputs':{'fields':{'temperature_c':{'station':'KORD','status':'FRESH','value':24,'observed_at_utc':'2026-09-09T19:50:00Z','received_at_utc':'2026-09-09T19:51:00Z'}}}}}
 return {'captures':[{'received_at':'2026-09-09T20:01:00Z','source_sha256':'a'*64,'events':[e]}],'outcomes':[]}
def test_us_retained_pending_not_fake_training():
 r=build(sample())[0];assert r['station']=='KORD' and r['features']['temperature_c']==24 and not r['training_eligible'] and r['target'] is None
def test_future_forecast_blocks():
 d=sample();d['captures'][0]['events'][0]['model']['forecast_run_provenance']['gfs']['generated_at_utc']='2026-09-09T21:00:00Z';assert 'FORECAST_PROVENANCE_INCOMPLETE' in build(d)[0]['issues']
def test_wrong_station_feature_excluded():
 d=sample();d['captures'][0]['events'][0]['weather']['heating_inputs']['fields']['temperature_c']['station']='KHOU';assert 'temperature_c' not in build(d)[0]['features']
def test_repeats_not_extra_hourly_votes():
 d=sample();d['captures']*=2;assert len(build(d))==1
