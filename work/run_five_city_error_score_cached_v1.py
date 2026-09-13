#!/usr/bin/env python3
"""Semantics-preserving memoization around the original scorer; caches are disposable."""
from pathlib import Path
import argparse,sys,json,sqlite3,hashlib,time
from functools import lru_cache
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import work.run_five_city_error_score_incremental_v1 as original
import core.five_city_error_score_v1 as math_core

def digest(x):return hashlib.sha256(original.enc(x)).hexdigest()

class CachedEvaluator:
 def __init__(self,db,evaluate,fingerprint=digest):
  self.db=db;self.evaluate=evaluate;self.fingerprint=fingerprint;self.observations=None;self.clock=None;self.groups={};self.hits=0;self.misses=0
  db.execute('CREATE TABLE IF NOT EXISTS cache(case_id TEXT PRIMARY KEY,input_hash TEXT,at TEXT,result TEXT)')
 def __call__(self,case,passport,final,observations,at):
  if observations is not self.observations or self.clock!=at:
   self.observations=observations;self.clock=at;groups=defaultdict(list)
   for p in observations:
    if math_core.utc(p['received'])<=math_core.utc(at):groups[(p['station'],p['day'])].append(p)
   self.groups={k:(v,digest(v)) for k,v in groups.items()}
  r=case['row'];points,ph=self.groups.get((r['station'],r['local_date']),([],digest([])))
  cid=self.fingerprint(case);key=digest([cid,passport,final,ph]);now=math_core.utc(at)
  cacheable=True
  for obj,field in ((passport,'collected_at_utc'),(final,'label_known_by_utc')):
   if obj:
    try:cacheable=cacheable and math_core.utc(obj[field])<=now
    except (KeyError,ValueError,TypeError):cacheable=False
  old=self.db.execute('SELECT input_hash,at,result FROM cache WHERE case_id=?',(cid,)).fetchone()
  if cacheable and old and old[0]==key and math_core.utc(old[1])<=now:
   self.hits+=1;return json.loads(old[2])
  self.misses+=1;result=self.evaluate(case,passport,final,points,at)
  if cacheable:self.db.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?,?)',(cid,key,at,original.enc(result).decode()))
  return result


class CachedMean:
 def __init__(self,db,calculate):
  self.db=db;self.calculate=calculate;self.hits=0;self.misses=0
  db.execute('CREATE TABLE IF NOT EXISTS mean_cache(input_hash TEXT PRIMARY KEY,value TEXT)')
 def __call__(self,model,variant):
  key=digest([model['observation_used']['sampled_high_water_c'],model['components'][variant]])
  old=self.db.execute('SELECT value FROM mean_cache WHERE input_hash=?',(key,)).fetchone()
  if old:
   self.hits+=1;return json.loads(old[0])
  self.misses+=1;value=self.calculate(model,variant)
  self.db.execute('INSERT INTO mean_cache VALUES(?,?)',(key,json.dumps(value,allow_nan=False)))
  return value

def run(root,out):
 out.mkdir(parents=True,exist_ok=True);start=time.monotonic()
 with sqlite3.connect(out/'evaluation_cache.sqlite',timeout=2) as cache:
  cache.execute('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT)')
  paths=['work/run_five_city_error_score_incremental_v1.py','work/run_five_city_error_score_cached_v1.py','work/run_five_city_error_score_v1.py','core/five_city_error_score_v1.py','core/free_metar_final_max_v2.py','core/free_market_model_v2.py']
  identity=digest({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths})
  old=cache.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
  if old and old[0]!=identity:
   cache.execute('DROP TABLE IF EXISTS cache');cache.execute('DROP TABLE IF EXISTS mean_cache')
  cache.execute("INSERT OR REPLACE INTO meta VALUES('identity',?)",(identity,))
  page=cache.execute('pragma page_size').fetchone()[0];cache.execute('pragma max_page_count='+str(64*1048576//page))
  fn=original.evaluate;nodes=math_core.maximum_nodes;wrapped=CachedEvaluator(cache,fn,lambda c:original.CASE_HASHES[id(c)])
  mean=math_core.mean_max;means=CachedMean(cache,mean)
  math_core.mean_max=means
  original.evaluate=wrapped;math_core.maximum_nodes=lru_cache(maxsize=64)(nodes)
  try:result=original.run(root,out);cache.commit()
  finally:original.evaluate=fn;math_core.maximum_nodes=nodes;math_core.mean_max=mean
  perf=dict(generated_at_utc=original.now(),elapsed_seconds=time.monotonic()-start,mean_cache_hits=means.hits,mean_calculations=means.misses,cache_hits=wrapped.hits,evaluated_cases=wrapped.misses,implementation_identity=identity,scoring_identity=result['identity'])
  tmp=out/'performance.tmp';tmp.write_text(json.dumps(perf));tmp.replace(out/'performance.json')
  return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(run(a.root,a.output)))
