import json,sqlite3
from core.measurement_history_index_v1 import ensure_schema,recent_observations,expired_unchecked,mark_expired_checked


def database():
    db=sqlite3.connect(':memory:');db.executescript('CREATE TABLE observations(id TEXT PRIMARY KEY,body TEXT);CREATE TABLE probes(id TEXT PRIMARY KEY,ready REAL,body TEXT);CREATE TABLE outcomes(id TEXT PRIMARY KEY,body TEXT);');ensure_schema(db);return db


def test_observation_clock_matches_scan_and_corrections():
    db=database()
    for i,t in enumerate([1,200,100,None]):db.execute('INSERT INTO observations VALUES (?,?)',(str(i),json.dumps({'ready':t})))
    db.commit();epoch=lambda x:x
    assert recent_observations(db,100,epoch)==[{'ready':200},{'ready':100}]
    db.execute('UPDATE observations SET body=? WHERE id=?',(json.dumps({'ready':300}),'0'));db.commit()
    assert recent_observations(db,250,epoch)==[{'ready':300}]
    db.execute("DELETE FROM observations WHERE id='0'");db.commit()
    assert recent_observations(db,250,epoch)==[]


def test_expired_checks_only_once_and_invalidates():
    db=database();db.execute("INSERT INTO probes VALUES('a',1,'pending')");db.commit()
    assert list(expired_unchecked(db,2))==[('a','pending')]
    db.execute('UPDATE probes SET body=? WHERE id=?',('expired','a'));mark_expired_checked(db,'a');db.commit()
    assert list(expired_unchecked(db,2))==[]
    db.execute("UPDATE probes SET body='corrected' WHERE id='a'");db.commit()
    assert list(expired_unchecked(db,2))==[('a','corrected')]
    mark_expired_checked(db,'a');db.execute("INSERT INTO outcomes VALUES('x','{}')");db.commit();db.execute("DELETE FROM outcomes WHERE id='x'");db.commit()
    assert list(expired_unchecked(db,2))==[('a','corrected')]


def test_candidate_expiry_updates_only_selected_probe():
    import ast
    from pathlib import Path
    from core.measurement_history_index_v1 import expired_unchecked,mark_expired_checked
    path=Path('outputs/server68_load_repair_20260911/candidate/run_five_city_measurement_v1.py')
    tree=ast.parse(path.read_text())
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.For) and isinstance(n.iter,ast.Call) and isinstance(n.iter.func,ast.Name) and n.iter.func.id=='expired_unchecked')
    db=database();db.execute('INSERT INTO probes VALUES(?,?,?)',('old',1,json.dumps({'status':'PENDING','entry':None})));db.execute('INSERT INTO probes VALUES(?,?,?)',('future',999999,json.dumps({'status':'PENDING','entry':None})));db.commit()
    env=dict(db=db,clock=10000,expired_unchecked=expired_unchecked,mark_expired_checked=mark_expired_checked,json=json,encoded=json.dumps,policy={'exit_horizons_seconds':[900,3600]})
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),env)
    rows=dict(db.execute('SELECT id,body FROM probes'))
    assert json.loads(rows['old'])['status']=='EXPIRED_NO_ENTRY'
    assert json.loads(rows['future'])['status']=='PENDING'
    assert list(expired_unchecked(db,2200))==[]
