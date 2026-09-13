import sqlite3,datetime,json
from work.run_omo_source_experiment_v1 import record,parse_omo

def test_repeat_and_correction_preserve_first_seen():
 db=sqlite3.connect(':memory:');db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,source TEXT,station TEXT,observation TEXT,available_at TEXT,first_seen TEXT,poll TEXT,body BLOB)')
 t=datetime.datetime(2026,9,9,7,30,tzinfo=datetime.timezone.utc)
 r=dict(source='omo',station='KATL',observation_time='2026-09-09T07:20:00+00:00',available_at='2026-09-09T07:25:00+00:00',temperature_c=22.,qc='V')
 assert record(db,r,'a',t,True)=='new'
 assert record(db,dict(r,available_at=t.isoformat()),'b',t,False)=='duplicate'
 assert record(db,dict(r,temperature_c=23.),'b',t,False)=='new'
 bodies=[json.loads(x[0]) for x in db.execute('SELECT body FROM records')]
 assert bodies[0]['available_at']==r['available_at']
 assert bodies[0]['initial_left_censored'] and bodies[1]['correction_or_qc_revision']
 assert not bodies[1]['initial_left_censored']
 assert record(db,dict(r,observation_time='2026-09-09T08:00:00+00:00'),'c',t,False)=='rejected'

def test_real_fixture_station_scope_and_units():
 from pathlib import Path
 p=Path('outputs/madis_omo_audit_20260909/20260909_0700.gz')
 if not p.exists():
  import pytest;pytest.skip('audit fixture not present')
 rr=parse_omo(p.read_bytes());assert len({r['station'] for r in rr})==10
 assert all(-80<r['temperature_c']<65 for r in rr)
 assert not any(r['station']=='KBKF' for r in rr)
