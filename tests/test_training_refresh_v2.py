import fcntl
import json
import sqlite3
from pathlib import Path
import pytest
from work import run_ten_city_training_refresh_v2 as runner
from work.export_ten_city_training_snapshot_bounded_v2 import ordered_payloads


def source(tmp_path):
    path=tmp_path/'source.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE example(value INTEGER)')
        db.execute('INSERT INTO example VALUES(42)')
    return path


def successful_export(db, out, selection, **kwargs):
    out.mkdir();(out/'training_rows.jsonl').write_text('{"unchanged":true}\n')
    return dict(rows=1,coverage_pass_rows=0,weights_deployed=False)


def test_order_matches_original_including_equal_timestamps():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE captures(id TEXT,received TEXT,body BLOB)')
        db.executemany('INSERT INTO captures VALUES(?,?,?)', [('z','2',b'z'),('b','1',b'b'),('a','1',b'a')])
        assert list(ordered_payloads(db,'captures'))==db.execute('SELECT received,body FROM captures ORDER BY received,id').fetchall()
        db.execute('CREATE TABLE outcomes(received TEXT,body BLOB)')
        db.executemany('INSERT INTO outcomes VALUES(?,?)',[('2',b'z'),('1',b'b'),('1',b'a')])
        assert list(ordered_payloads(db,'outcomes'))==db.execute('SELECT received,body FROM outcomes ORDER BY received').fetchall()


def test_failed_export_keeps_previous_result_and_cleans_scratch(tmp_path,monkeypatch):
    src=source(tmp_path);out=tmp_path/'out';out.mkdir();(out/'latest.json').write_text('{"old":true}')
    def fail(*args,**kwargs):raise RuntimeError('interrupted')
    monkeypatch.setattr(runner,'export_with_targets',fail)
    with pytest.raises(RuntimeError):runner.refresh(src,out)
    assert json.loads((out/'latest.json').read_text())=={'old':True}
    assert list((out/'.training-work-v2').iterdir())==[]


def test_recovery_removes_only_owned_work_before_quota_check(tmp_path,monkeypatch):
    src=source(tmp_path);out=tmp_path/'out';orphan=out/'.training-work-v2/run-interrupted';orphan.mkdir(parents=True)
    (orphan/'owner.json').write_text(json.dumps({'owner':runner.OWNER}))
    with (orphan/'source.sqlite').open('wb') as f:f.truncate(257*1024*1024)
    durable=out/'retained';durable.mkdir();(durable/'evidence').write_text('keep')
    monkeypatch.setattr(runner,'export_with_targets',successful_export)
    r=runner.refresh(src,out)
    assert r['rows']==1 and r['cleaned_abandoned_work']==['run-interrupted']
    assert (durable/'evidence').read_text()=='keep'
    assert not orphan.exists() and not r['calibration_promoted']
    (out/'latest.json').unlink()
    monkeypatch.setattr(runner,'export_with_targets',lambda *a,**kw:pytest.fail('cached output must be reused'))
    assert runner.refresh(src,out)['artifact_directory']==r['artifact_directory']
    assert (out/'latest.json').exists()


def test_lock_prevents_cleaning_active_writer(tmp_path,monkeypatch):
    src=source(tmp_path);out=tmp_path/'out';out.mkdir();scratch=out/'.training-work-v2';scratch.mkdir();unknown=scratch/'unowned';unknown.write_text('keep')
    with (out/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):runner.refresh(src,out)
    assert unknown.read_text()=='keep'


def test_unknown_work_is_preserved(tmp_path):
    out=tmp_path/'out';unknown=out/'.training-work-v2/run-unknown';unknown.mkdir(parents=True);(unknown/'data').write_text('keep')
    with pytest.raises(ValueError,match='WORK_OWNER_MISSING'):runner.clean_work(out)
    assert (unknown/'data').read_text()=='keep'


def test_sigterm_unwinds_temporary_directory(tmp_path,monkeypatch):
    src=source(tmp_path);out=tmp_path/'out'
    def stop(*args,**kwargs):runner.stop(15,None)
    monkeypatch.setattr(runner,'export_with_targets',stop)
    with pytest.raises(SystemExit):runner.refresh(src,out)
    assert list((out/'.training-work-v2').iterdir())==[]


def test_cache_reuse_correction_and_corruption(tmp_path,monkeypatch):
    import gzip,hashlib
    from work import export_ten_city_training_snapshot_bounded_v2 as module
    path=tmp_path/'cache.sqlite'
    raw=lambda x:gzip.compress(json.dumps({'S|day':{'official_daily_max_c':x,'unused':'payload'}}).encode(),mtime=0)
    first=raw(23); revised=raw(22)
    cache=module.CompactCache(path)
    assert cache.decode('outcomes',first)['S|day']['official_daily_max_c']==23
    cache.close()
    cache=module.CompactCache(path)
    original=module.compact_input
    monkeypatch.setattr(module,'compact_input',lambda *a:pytest.fail('warm input must be reused'))
    assert cache.decode('outcomes',first)['S|day']['official_daily_max_c']==23
    monkeypatch.setattr(module,'compact_input',original)
    assert cache.decode('outcomes',revised)['S|day']['official_daily_max_c']==22
    cache.db.execute('UPDATE cache SET body=? WHERE key=?',(b'corrupted','outcomes:'+hashlib.sha256(first).hexdigest()))
    assert cache.decode('outcomes',first)['S|day']['official_daily_max_c']==23
    cache.close()


def test_cache_namespace_change_rebuilds(tmp_path):
    from work.export_ten_city_training_snapshot_bounded_v2 import CompactCache
    path=tmp_path/'cache.sqlite';cache=CompactCache(path)
    cache.db.execute('INSERT INTO cache VALUES (?,?,?)',('obsolete',b'x','bad'))
    cache.db.execute("UPDATE metadata SET namespace='old-code'");cache.close()
    cache=CompactCache(path)
    assert cache.db.execute('SELECT COUNT(*) FROM cache').fetchone()[0]==0
    cache.close()


def test_cache_preserves_nonfinite_input_for_original_validation(tmp_path):
    import gzip,math
    from work.export_ten_city_training_snapshot_bounded_v2 import CompactCache
    blob=gzip.compress(b'{"S|day":{"official_daily_max_c":NaN}}')
    cache=CompactCache(tmp_path/'cache.sqlite')
    assert math.isnan(cache.decode('outcomes',blob)['S|day']['official_daily_max_c'])
    assert math.isnan(cache.decode('outcomes',blob)['S|day']['official_daily_max_c'])
    cache.close()
