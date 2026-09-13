"""Fresh bounded SQLite metadata inventory; identify filesystem aliases."""
import csv
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
code='''import json,os
from pathlib import Path
base=Path('/opt/weather-hunt/state/server68/outputs')
rows=[]
for current,dirs,files in os.walk(base,followlinks=False):
 for name in files:
  if not name.endswith('.sqlite'):continue
  path=Path(current)/name
  try:
   s=path.stat();rows.append(dict(path=str(path),device=s.st_dev,inode=s.st_ino,bytes=s.st_size))
  except OSError:rows.append(dict(path=str(path),error='STAT_FAILED'))
print(json.dumps(rows))
'''
run=subprocess.run(['ssh','-o','BatchMode=yes','root@68.183.9.4','nice -n 19 python3 -'],input=code.encode(),capture_output=True,check=True,timeout=60)
fresh=json.loads(run.stdout)
known={r['path'] for r in csv.DictReader((ROOT/'outputs/version_preservation_20260913/database_classification.csv').open())}
identities={(r['device'],r['inode']):r['path'] for r in fresh if r['path'] in known and 'error' not in r}
extras=[]
for row in fresh:
 if row['path'] in known:continue
 row['same_file_as']=identities.get((row.get('device'),row.get('inode')))
 extras.append(row)
result={'files':fresh,'additional_paths':extras,'missing_known':sorted(known-{r['path'] for r in fresh})}
folder=sorted((ROOT/'backups').glob('server68-databases-*'))[-1]
(folder/'fresh-inventory.json').write_text(json.dumps(result,indent=2))
print(json.dumps({'files':len(fresh),'additional_paths':extras,'missing_known':result['missing_known']},indent=2))
