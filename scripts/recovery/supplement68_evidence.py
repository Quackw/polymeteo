"""Preserve missing immutable evidence and bounded current JSON; inventory journals."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[2]
FOLDER=ROOT/'backups/server68-databases-20260913T174631Z'
PRIOR=ROOT/'backups/verified-20260913T170134.789783Z/paper-evidence.tar'
refs=json.loads((FOLDER/'external-path-candidates.json').read_text())['references']
with tarfile.open(PRIOR) as archive:known={m.name for m in archive.getmembers() if m.isfile()}
needed=sorted(p for p in refs if p.lstrip('/') not in known)
code='''import json,tarfile,io,sys,hashlib
from pathlib import Path
paths=PATHS
result=[]
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as archive:
 for name in paths:
  path=Path(name);row={'source':name}
  if '..' in path.parts or not name.startswith('/opt/weather-hunt/'):raise ValueError('UNSAFE_PATH')
  if not path.is_file():row['status']='MISSING'
  else:
   before=path.stat();row['bytes']=before.st_size
   if path.suffix=='.jsonl':row['status']='JOURNAL_REQUIRES_PREFIX_OR_ARCHIVE'
   elif before.st_size>32*1024**2:row['status']='SIZE_LIMIT'
   else:
    body=path.read_bytes();after=path.stat()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):row['status']='CHANGED'
    else:
     info=tarfile.TarInfo(name.lstrip('/'));info.size=len(body);info.mode=0o600
     archive.addfile(info,io.BytesIO(body));row.update(status='COPIED',sha256=hashlib.sha256(body).hexdigest())
  if row.get('status')!='COPIED' and path.suffix=='.jsonl':
   packed=Path(name+'.gz')
   if packed.is_file():row['compressed_alternative']={'path':str(packed),'bytes':packed.stat().st_size}
  result.append(row)
 body=json.dumps(result).encode();info=tarfile.TarInfo('manifest.json');info.size=len(body)
 archive.addfile(info,io.BytesIO(body))
'''.replace('PATHS',repr(needed))
path=FOLDER/'additional-evidence.tar.gz'
with path.open('xb') as out:
 subprocess.run(['ssh','-o','BatchMode=yes','root@68.183.9.4','nice -n 19 ionice -c 3 python3 -'],input=code.encode(),stdout=out,check=True,timeout=600)
verified=0
with tarfile.open(path,'r:gz') as archive:
 manifest=json.load(archive.extractfile('manifest.json'))
 for row in manifest:
  if row['status']!='COPIED':continue
  body=archive.extractfile(row['source'].lstrip('/')).read()
  if hashlib.sha256(body).hexdigest()!=row['sha256'] or len(body)!=row['bytes']:raise ValueError('HASH_MISMATCH')
  if row['source'].endswith('.gz'):gzip.decompress(body)
  verified+=1
(FOLDER/'additional-evidence-verification.json').write_text(json.dumps({'verified':verified,'files':manifest},indent=2))
print(json.dumps({'verified':verified,'unresolved':[r for r in manifest if r['status']!='COPIED']},indent=2))
