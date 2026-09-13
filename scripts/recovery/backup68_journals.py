"""Capture approved journals and verify JSON, hashes and every append index offset locally."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[2]
def main():
    rows=json.loads((ROOT/'backups/server68-databases-20260913T174631Z/additional-evidence-verification.json').read_text())['files']
    paths=sorted({r['source'] for r in rows if r['source'].startswith('/opt/weather-hunt/state/') and r['source'].endswith('.jsonl')})
    if len(paths)!=23:raise ValueError('REVIEW_CHANGED_SCOPE')
    if shutil.disk_usage(ROOT/'backups').free<2*1024**3:raise ValueError('LOCAL_HEADROOM')
    folder=ROOT/'backups'/datetime.now(timezone.utc).strftime('server68-journals-%Y%m%dT%H%M%SZ');folder.mkdir(mode=0o700)
    for name in ('capture68_journals.py','backup68_journals.py'):shutil.copyfile(Path(__file__).parent/name,folder/name)
    code=(Path(__file__).parent/'capture68_journals.py').read_text().split("if __name__=='__main__':")[0]
    code+='\ncapture('+repr(paths)+',sys.stdout.buffer)\n'
    path=folder/'journals.tar.gz.partial'
    with path.open('xb') as out:
        subprocess.run(['ssh','-o','BatchMode=yes','root@68.183.9.4','nice -n 19 ionice -c 3 python3 -'],input=code.encode(),stdout=out,check=True,timeout=300)
    target=folder/'journals.tar.gz';path.rename(target)
    restored=folder/'restored';restored.mkdir();mapping={}
    with tarfile.open(target) as archive:
        manifest=json.load(archive.extractfile('manifest.json'))
        for i,row in enumerate(manifest['files']):
            local=restored/str(i)
            with archive.extractfile(row['member']) as source,local.open('xb') as dest:shutil.copyfileobj(source,dest)
            with local.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            if digest!=row['sha256'] or local.stat().st_size!=row['bytes']:raise ValueError('HASH_MISMATCH')
            mapping[row['source']]=local
            if row['source'].endswith('.jsonl'):
                count=0
                with local.open('rb') as stream:
                    for line in stream:
                        if not line.endswith(b'\n'):raise ValueError('PARTIAL_LINE')
                        json.loads(line);count+=1
                row['json_lines']=count
    for pair in manifest['pairs']:
        db=sqlite3.connect(mapping[pair['index']].as_uri()+'?mode=ro',uri=True)
        if db.execute('pragma integrity_check').fetchall()!=[('ok',)]:raise ValueError('SQLITE_INTEGRITY')
        if db.execute('select count(*) from pending').fetchone()[0]:raise ValueError('PENDING')
        count=0
        with mapping[pair['journal']].open('rb') as stream:
            for digest,offset,length in db.execute('select hash,offset,length from line_offsets order by offset'):
                stream.seek(offset);raw=stream.read(length)
                if not raw.endswith(b'\n') or digest not in [hashlib.sha256(x.encode()).hexdigest() for x in raw.decode().splitlines()]:
                    raise ValueError('INDEX_OFFSET_MISMATCH')
                count+=1
        pair['verified_offsets']=count;db.close()
    result={'status':'VERIFIED_JOURNALS_AND_PAIRS','manifest':manifest}
    (folder/'receipt.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({'status':result['status'],'directory':str(folder),'files':len(mapping),'pairs':manifest['pairs']},indent=2))

if __name__=='__main__':main()
