import datetime as dt
import importlib.util
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('iem',Path(__file__).resolve().parents[1]/'scripts/iem_us_heating_v1.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def day_rows(day='2026-06-01'):
 start=dt.datetime.fromisoformat(day+'T04:00:00+00:00')
 return [dict(station='KATL',local_date=day,observed_at_utc=(start+dt.timedelta(minutes=5*i)).isoformat(),temperature_c=20 if i<144 else 25,wind_knots='5',relative_humidity='50',cloud_cover='CLR') for i in range(288)]

def test_temperature_and_station():
 assert m.temperature({'tmpf':'68'},'KATL')==(20,'tmpf')
 assert m.temperature({'tmpf':'M','metar':'KATL 010000Z AUTO M02/M04 RMK T10231040'},'KATL')==(-2.3,'raw_metar_T_group')
 with pytest.raises(ValueError):m.temperature({'tmpf':'68','metar':'KMIA 010000Z'},'KATL')

def test_future_only_changes_target():
 rows=day_rows();a,_=m.build(rows)
 for r in rows[144:]:r['temperature_c']=30
 b,_=m.build(rows)
 x=next(r for r in a if r['local_hour']==10);y=next(r for r in b if r['local_hour']==10)
 assert {k:v for k,v in x.items() if not k.startswith('target_')}=={k:v for k,v in y.items() if not k.startswith('target_')}
 assert y['target_remaining_gain_c']-x['target_remaining_gain_c']==5

def test_gap_and_conflict_reject_day():
 rows=day_rows()
 assert m.build(rows)[1][0]['eligible']
 assert not m.build(rows[:100]+rows[130:])[0]
 assert not m.build(rows+[dict(rows[0],temperature_c=99)])[0]

def test_local_midnight_normalization():
 receipt=dict(start='2026-06-01T00:00:00+00:00',end='2026-06-02T00:00:00+00:00',received='now',sha256='test')
 rows,bad=m.normalize(b'station,valid,tmpf\nATL,2026-06-01 03:55,68\nATL,2026-06-01 04:00,69.8\n',receipt)
 assert not bad
 assert [r['local_date'] for r in rows]==['2026-05-31','2026-06-01']

def test_holdout_not_used_for_training():
 rows=[]
 for i in range(12):
  date=(dt.date(2026,6,1)+dt.timedelta(days=i)).isoformat()
  examples,_=m.build(day_rows(date));rows.extend(examples)
 a=m.baseline(rows)
 for r in rows:
  if r['local_date']>=a['holdout_start']:r['target_remaining_gain_c']+=100
 b=m.baseline(rows)
 assert a['parameters']==b['parameters']
 assert b['scores'][0]['median_gain_baseline_mae_c']>a['scores'][0]['median_gain_baseline_mae_c']
