import sqlite3,gzip,json,hashlib,tarfile
from pathlib import Path
import argparse,sys
parser=argparse.ArgumentParser();parser.add_argument('--backup-dir',type=Path,default=Path(__file__).resolve().parents[2]/'backups/version-preservation-20260913');parser.add_argument('--report-dir',type=Path)
args=parser.parse_args();B=args.backup_dir;P=args.report_dir or B;P.mkdir(parents=True,exist_ok=True)
def digest(x):return hashlib.sha256(x).hexdigest()
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
c=sqlite3.connect(':memory:');dbraw=gzip.decompress((B/'paper-consistent.sqlite.gz').read_bytes());c.deserialize(dbraw);assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
refs={}
def walk(x):
 if isinstance(x,dict):
  if isinstance(x.get('path'),str) and x['path'].startswith('/opt/'):
   refs[json.dumps(x,sort_keys=True)]=x
  for v in x.values():walk(v)
 elif isinstance(x,list):
  for v in x:walk(v)
for b,r in c.execute('select evidence,report from generations'):
 walk(json.loads(gzip.decompress(b)));walk(json.loads(r))
errors=[];verified=0;unchecked=[];manifest={}
with tarfile.open(B/'paper-evidence.tar') as t:
 members={m.name:m for m in t.getmembers()};cache={}
 for ref in refs.values():
  path=ref['path'];name=path.lstrip('/')
  if name not in members:errors.append(dict(path=path,error='MISSING'));continue
  try:
   if name not in cache:
    raw=t.extractfile(members[name]).read();body=gzip.decompress(raw) if name.endswith('.gz') else raw
    cache[name]=(digest(raw),digest(body),digest(canonical(json.loads(body))))
    manifest[path]=digest(raw)
   rawsha,bodysha,jsonsha=cache[name];checks=[]
   for key in ['gzip_sha256','content_sha256','canonical_snapshot_sha256','canonical_authority_sha256','sha256']:
    if key in ref:checks.append((key,ref[key],rawsha if key=='gzip_sha256' else bodysha if key=='content_sha256' else jsonsha))
   if not checks:unchecked.append(path)
   for key,expected,actual in checks:
    if expected!=actual:errors.append(dict(path=path,error='HASH_MISMATCH',field=key))
   if checks and all(a==b for _,a,b in checks):verified+=1
  except Exception as e:errors.append(dict(path=path,error=type(e).__name__))
result=dict(database_sha256=digest(dbraw),database_integrity='ok',unique_reference_objects=len(refs),verified_reference_objects=verified,files_with_verified_content=len(manifest),references_without_hash=len(unchecked),errors=errors,network_used_for_verification=False)
(P/'paper_kit_verification.json').write_text(json.dumps(result,indent=2));(B/'paper-evidence-manifest.json').write_text(json.dumps(manifest,indent=2));print(json.dumps({k:v if k!='errors' else len(v) for k,v in result.items()}))

sys.exit(1 if errors or unchecked or not refs else 0)
