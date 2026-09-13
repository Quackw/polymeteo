import gzip,hashlib,json,sqlite3
from core.paper_peak_context_v1 import read_context


def fixture(tmp_path):
 models=[]
 with sqlite3.connect(tmp_path/'evidence.sqlite') as db:
  db.execute('CREATE TABLE state(id INTEGER PRIMARY KEY,body TEXT)');db.execute('INSERT INTO state VALUES(1,?)',(json.dumps({'LTAC|2026-09-12':[{'station':'LTAC'}]}),))
  db.execute('CREATE TABLE curves(sha TEXT PRIMARY KEY,body BLOB)')
  for name in ('gfs','icon'):
   body=json.dumps(dict(station='LTAC',local_date='2026-09-12',model=name,curve=[])).encode();key=hashlib.sha256(body).hexdigest()
   models.append(dict(model=name,curve_sha256=key));db.execute('INSERT INTO curves VALUES(?,?)',(key,gzip.compress(body)))
 (tmp_path/'latest.json').write_text(json.dumps({'events':[dict(station='LTAC',local_date='2026-09-12',models=models)]}))
 return models


def test_loads_same_station_day_curves_without_claiming_peak(tmp_path):
 fixture(tmp_path);r=read_context(tmp_path,'LTAC','2026-09-12')
 assert r['status']=='EVIDENCE_LOADED' and len(r['forecasts'])==2
 assert r['history']==[{'station':'LTAC'}]
 assert r['post_peak_confirmed'] is False and r['calibration_validated'] is False
 assert read_context(tmp_path,'LTFM','2026-09-12')['status']=='UNAVAILABLE'


def test_tampered_curve_is_rejected(tmp_path):
 models=fixture(tmp_path)
 with sqlite3.connect(tmp_path/'evidence.sqlite') as db:db.execute('UPDATE curves SET body=? WHERE sha=?',(gzip.compress(b'{}'),models[0]['curve_sha256']))
 assert read_context(tmp_path,'LTAC','2026-09-12')['status']=='UNAVAILABLE'


def test_missing_database_is_not_created(tmp_path):
 (tmp_path/'latest.json').write_text(json.dumps({'events':[dict(station='LTAC',local_date='2026-09-12',models=[{'model':'gfs'},{'model':'icon'}])]}))
 assert read_context(tmp_path,'LTAC','2026-09-12')['status']=='UNAVAILABLE'
 assert not (tmp_path/'evidence.sqlite').exists()
