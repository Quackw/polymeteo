#!/usr/bin/env python3
"""Cache pure numerical work; preserve original inputs, clocks, math and journals."""
import argparse
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import importlib
import json
from pathlib import Path
import sqlite3
import sys
import time


@contextmanager
def cached_math(core, db, identity):
    """Only cache the scalar CDF: no forecast, receipt, market or decision reuse."""
    db.execute('CREATE TABLE IF NOT EXISTS identity(value TEXT)')
    old=db.execute('SELECT value FROM identity').fetchone()
    if old and old[0]!=identity:db.execute('DROP TABLE IF EXISTS cdf')
    db.execute('DELETE FROM identity');db.execute('INSERT INTO identity VALUES(?)',(identity,))
    db.execute('CREATE TABLE IF NOT EXISTS cdf(key TEXT PRIMARY KEY,value TEXT)')
    # Disposable bounded cache; never touches observation/model journals.
    if db.execute('SELECT count(*) FROM cdf').fetchone()[0]>4096:db.execute('DELETE FROM cdf')
    original=core.cdf_at;counts=dict(hits=0,misses=0)
    @lru_cache(maxsize=512)
    def calculate(edge,nodes,gap_sigma,gap_mean):
        key=hashlib.sha256(json.dumps([edge,nodes,gap_sigma,gap_mean],allow_nan=False,separators=(',',':')).encode()).hexdigest()
        found=db.execute('SELECT value FROM cdf WHERE key=?',(key,)).fetchone()
        if found:
            counts['hits']+=1;return json.loads(found[0])
        counts['misses']+=1;value=original(edge,nodes,gap_sigma,gap_mean)
        db.execute('INSERT OR REPLACE INTO cdf VALUES(?,?)',(key,json.dumps(value,allow_nan=False)))
        return value
    def call(edge,nodes,gap_sigma,gap_mean=0.):
        return calculate(edge,tuple(tuple(p) for p in nodes),gap_sigma,gap_mean)
    core.cdf_at=call
    try:yield counts
    finally:
        core.cdf_at=original;counts['memory_hits']=calculate.cache_info().hits
        db.commit()


def run(root,out,version,verify=False):
    sys.path.insert(0,str(root));start=time.monotonic()
    original=importlib.import_module('work.run_five_city_observation_pilot_v1' if version=='v1' else 'work.run_five_city_pilot_v2')
    core=importlib.import_module('core.free_metar_final_max_v2')
    identity=hashlib.sha256((root/'core/free_metar_final_max_v2.py').read_bytes()+Path(__file__).read_bytes()).hexdigest()
    out.mkdir(parents=True,exist_ok=True)
    if verify:
        assert version=='v1'
        source=root/'outputs/five_city_observation_pilot_v1/journal.sqlite'
        with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True) as src:
            rid=src.execute('SELECT id FROM runs ORDER BY at DESC LIMIT 1').fetchone()[0]
            before=original.replay(src,rid)
            with sqlite3.connect(out/'numeric_cache.sqlite',timeout=3) as cache,cached_math(core,cache,identity) as counts:
                after=original.replay(src,rid)
            assert before==after,'cached_replay_changed'
            result=dict(verification='identical_original_and_cached_replay',run_id=rid,proof=after)
    else:
        with sqlite3.connect(out/'numeric_cache.sqlite',timeout=3) as cache,cached_math(core,cache,identity) as counts:
            result=original.run(root,out) if version=='v1' else original.run(root,out,limit=1)
    perf=dict(elapsed_seconds=time.monotonic()-start,implementation_identity=identity,version=version,**counts)
    tmp=out/'math_performance.tmp';tmp.write_text(json.dumps(perf));tmp.replace(out/'math_performance.json')
    return dict(result=result,performance=perf)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--version',choices=['v1','v2'],required=True);p.add_argument('--verify',action='store_true');a=p.parse_args()
    print(json.dumps(run(a.root,a.output,a.version,a.verify)))
