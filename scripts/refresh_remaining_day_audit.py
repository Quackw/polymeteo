"""Read-only refresh of the established remaining-heating replay and paired audit."""
from datetime import datetime,timezone
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
from contextlib import closing
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--archive',type=Path);args=parser.parse_args()
    folder=ROOT/'outputs'/datetime.now(timezone.utc).strftime('remaining_day_refresh_%Y%m%dT%H%M%SZ')
    folder.mkdir()
    code='''import gzip,json,sqlite3,sys
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone
db=sqlite3.connect('file:/opt/weather-hunt/state/server68/outputs/atomic_probability_passport/hourly_context_v1/evidence.sqlite?mode=ro',uri=True,timeout=3)
db.execute('begin')
curves={sha:json.loads(gzip.decompress(body)) for sha,body in db.execute('select sha,body from curves')}
runs=[dict(id=rid,received=received,report=json.loads(gzip.decompress(body))) for rid,received,body in db.execute('select id,received,body from runs order by received')]
db.close()
journal=[]
journal_path=Path('/opt/weather-hunt/state/server68/outputs/airport_observation_journal_v1/observations.sqlite')
if journal_path.exists() and runs:
    with closing(sqlite3.connect('file:'+str(journal_path)+'?mode=ro',uri=True,timeout=3)) as history:
        journal=[json.loads(body) for body, in history.execute('SELECT body FROM observations WHERE observed >= ? AND received <= ? ORDER BY observed,id', (runs[0]['received'][:10],runs[-1]['received']))]
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(curves=curves,runs=runs,observation_journal=journal,captured_at=datetime.now(timezone.utc).isoformat())).encode(),compresslevel=1,mtime=0))
'''
    if args.archive:
        packed=args.archive.read_bytes()
    else:
        run=subprocess.run(['ssh','-o','BatchMode=yes','root@68.183.9.4','nice -n 19 ionice -c 3 python3 -'],input=code.encode(),capture_output=True,timeout=60,check=True)
        packed=run.stdout
    (folder/'archive.json.gz').write_bytes(packed)
    data=json.loads(gzip.decompress(packed))
    replay=load('remaining_replay',ROOT/'scripts/research/replay_remaining_heating.py')
    audit=load('paired_audit',ROOT/'scripts/research/paired_heating_audit.py')
    scored,receipt=replay.run(data);paired=audit.evaluate(scored)
    (folder/'predictions.json.gz').write_bytes(gzip.compress(json.dumps(scored).encode(),mtime=0))
    (folder/'paired.json').write_text(json.dumps(paired,indent=2))
    receipt.update(captured_at=data['captured_at'],archive_sha256=hashlib.sha256(packed).hexdigest(),
        code_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            ROOT/'scripts/research/replay_remaining_heating.py',ROOT/'scripts/research/paired_heating_audit.py',
            ROOT/'core/remaining_heating_state_v1.py',ROOT/'core/remaining_heating_score_v1.py',
            ROOT/'core/airport_observation_journal_v1.py')})
    (folder/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps({'folder':str(folder),'receipt':receipt,'metrics':paired['metrics']},indent=2))

if __name__=='__main__':main()
