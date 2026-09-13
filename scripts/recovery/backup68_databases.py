"""Run the selected server68 SQLite preservation and offline restore verification."""
import csv
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile

ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--additional-from',type=Path)
    args=parser.parse_args()
    source=ROOT/'outputs/version_preservation_20260913/database_classification.csv'
    rows=list(csv.DictReader(source.open()))
    selected=[r for r in rows if r['category'] in (
        'История и исследовательские доказательства','Бумажное состояние и история решений')]
    if len(selected)!=49: raise ValueError('REVIEW_CHANGED_SELECTION')
    if args.additional_from:
        inventory=json.loads(args.additional_from.read_text())
        selected=[r for r in inventory['additional_paths'] if r['path'].startswith(
            '/opt/weather-hunt/state/server68/outputs/paper_city_scope_inputs_v1/view/outputs/')]
        if len(selected)!=4:raise ValueError('REVIEW_CHANGED_ADDITIONAL_SELECTION')
        rows=selected
    if shutil.disk_usage(ROOT/'backups').free<10*1024**3: raise ValueError('LOCAL_HEADROOM')
    folder=ROOT/'backups'/datetime.now(timezone.utc).strftime('server68-databases-%Y%m%dT%H%M%SZ')
    folder.mkdir(mode=0o700)
    (folder/'selection.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    for filename in ('backup68_databases.py','capture68_databases.py'):
        shutil.copyfile(Path(__file__).parent/filename,folder/filename)
    code=(Path(__file__).parent/'capture68_databases.py').read_text().split("if __name__ == '__main__':")[0]
    code+='\nresult=capture('+repr([r['path'] for r in selected])+',sys.stdout.buffer)\nraise SystemExit(bool(result["errors"]))\n'
    temporary=folder/'databases.tar.gz.partial'
    with temporary.open('xb') as out:
        run=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15',
            'root@68.183.9.4','nice -n 19 ionice -c 3 python3 -'],input=code.encode(),stdout=out,timeout=1800)
    if run.returncode: raise RuntimeError('REMOTE_FAILED_ARCHIVE_RETAINED')
    archive_path=folder/'databases.tar.gz'; temporary.rename(archive_path)
    restored=folder/'restored';restored.mkdir(mode=0o700)
    results=[]
    with tarfile.open(archive_path,'r:gz') as archive:
        manifest=json.load(archive.extractfile('manifest.json'))
        if manifest['errors'] or {r['source'] for r in manifest['databases']} != {r['path'] for r in selected}:
            raise ValueError('INCOMPLETE_MANIFEST')
        for i,row in enumerate(manifest['databases']):
            target=restored/(str(i).zfill(3)+'.sqlite')
            with archive.extractfile(row['member']) as inp, target.open('xb') as out:shutil.copyfileobj(inp,out)
            digest=hashlib.file_digest(target.open('rb'),'sha256').hexdigest()
            if digest!=row['sha256'] or target.stat().st_size!=row['bytes']:raise ValueError('HASH_MISMATCH')
            db=sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)
            integrity=[x[0] for x in db.execute('pragma integrity_check')]
            tables=[x[0] for x in db.execute("select name from sqlite_master where type='table'")]
            db.close()
            if integrity!=['ok']:raise ValueError('INTEGRITY_FAILED')
            results.append(dict(row,restored=str(target),integrity='ok',tables=tables))
            print('VERIFIED '+str(i+1)+'/'+str(len(selected)),flush=True)
    receipt={'status':'VERIFIED_SQLITE_SNAPSHOTS','databases':results,
             'external_references_verified':False,'cross_database_atomic':False,
             'archive_sha256':hashlib.file_digest(archive_path.open('rb'),'sha256').hexdigest()}
    (folder/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps({'directory':str(folder),'status':receipt['status'],'count':len(results)}))

if __name__=='__main__':main()
