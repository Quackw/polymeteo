import tarfile,hashlib,json
from pathlib import Path
from collections import Counter
import argparse,sys
parser=argparse.ArgumentParser();parser.add_argument('--backup-dir',type=Path,default=Path(__file__).resolve().parents[2]/'backups/version-preservation-20260913');parser.add_argument('--report-dir',type=Path)
args=parser.parse_args();B=args.backup_dir;P=args.report_dir or B;P.mkdir(parents=True,exist_ok=True)
archive=B/'server174-data.tar.gz'
actual={};manifest=None
with tarfile.open(archive,mode='r|gz') as t:
 for m in t:
  f=t.extractfile(m)
  if m.name=='capture-manifest.json':manifest=json.load(f);continue
  h=hashlib.sha256();n=0;chunks=[]
  while True:
   b=f.read(1024*1024)
   if not b:break
   h.update(b);n+=len(b)
   if m.name.endswith('.json'):chunks.append(b)
  if chunks:json.loads(b''.join(chunks))
  actual['/'+m.name]=(h.hexdigest(),n)
assert manifest is not None
errors=[];verified=0
for r in manifest['files']:
 if r['status'] not in ('VERIFIED_JSON','VERIFIED_PREFIX','VERIFIED_LARGE_JSON'):errors.append(r);continue
 if actual.get(r['path'])!=(r['sha256'],r['bytes']):errors.append(dict(path=r['path'],status='LOCAL_HASH_MISMATCH'))
 else:verified+=1
supplement=archive.parent/'server174-large-json.tar.gz'
supplemental_verified=0
if supplement.exists():
 with tarfile.open(supplement) as t:
  ref=json.load(t.extractfile('manifest.json'));raw=t.extractfile(ref['path'].lstrip('/')).read()
  assert len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256']
  json.loads(raw)
  covered=[e for e in errors if e['path']==ref['path'] and e['status']=='SKIPPED_LARGE_JSON']
  if covered:
   errors=[e for e in errors if e not in covered];supplemental_verified=1
result=dict(supplemental_verified=supplemental_verified,total_verified=verified+supplemental_verified,captured_files=len(actual),verified=verified,source_statuses=dict(Counter(r['status'] for r in manifest['files'])),errors=errors,uncompressed_bytes=sum(n for h,n in actual.values()),cross_file_atomic=False)
(P/'server174_data_manifest.json').write_text(json.dumps(manifest,indent=2));(P/'server174_data_verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

sys.exit(1 if errors else 0)
