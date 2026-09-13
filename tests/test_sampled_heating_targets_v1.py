import gzip,json,sqlite3
from work.add_sampled_heating_targets_v1 import run

def test_future_same_source_only_and_no_continuous_peak_claim(tmp_path):
 dbpath=tmp_path/'x.sqlite'
 with sqlite3.connect(dbpath) as db:
  db.execute('create table captures(received text,body blob)')
  for hour,source,value in [(1,'metar',30),(2,'metar',31),(3,'other',40)]:
   at=f'2026-09-10T0{hour}:00:00+00:00'
   e=dict(icao='WSSS',local_date='2026-09-10',captured_at_utc=at,weather={'heating_inputs':{'fields':{'temperature_c':dict(station='WSSS',source=source,value=value,observed_at_utc=at,received_at_utc=at)}}})
   db.execute('insert into captures values(?,?)',(at,gzip.compress(json.dumps({'events':[e]}).encode())))
 inp=tmp_path/'in';out=tmp_path/'out'
 inp.write_text(json.dumps(dict(station='WSSS',day='2026-09-10',cutoff='2026-09-10T01:00:00+00:00'))+'\n')
 run(dbpath,inp,out);t=json.loads(out.read_text())['sampled_heating_target']
 assert t['future_sample_max_c']==31 and t['gain_above_current_c']==1
 assert t['continuous_daily_peak_proven'] is False and t['complete_day_proven'] is False
 assert t['sampled_window_coverage_pass'] is False
 assert t['local_day_ended'] is False
 assert t['max_unobserved_gap_seconds']>2100
