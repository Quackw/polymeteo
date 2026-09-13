"""Read-only source snapshots: historical journals and lock-consistent append pairs."""
import fcntl
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time

BASE=Path('/opt/weather-hunt/state/server68/outputs')

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def signature(path):
    s=path.stat();return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]

def snapshot_pair(journal, scratch):
    started=time.monotonic()
    with Path(str(journal)+'.append.lock').open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        before=signature(journal)
        copied=scratch/journal.name
        with journal.open('rb') as source,copied.open('xb') as target:
            while chunk:=source.read(1024**2):
                if time.monotonic()-started>10:raise TimeoutError('PAIR_COPY_LIMIT')
                target.write(chunk)
        index=Path(str(copied)+'.append.sqlite')
        source=sqlite3.connect(Path(str(journal)+'.append.sqlite').as_uri()+'?mode=ro',uri=True,timeout=1)
        target=sqlite3.connect(index)
        try:
            def progress(*unused):
                if time.monotonic()-started>10:raise TimeoutError('PAIR_COPY_LIMIT')
            source.backup(target,pages=128,progress=progress,sleep=.01)
            pending=target.execute('select count(*) from pending').fetchone()[0]
            recorded=target.execute('select value from meta where id=1').fetchone()
            if pending or not recorded or json.loads(recorded[0])!=before:
                raise ValueError('PAIR_NOT_SETTLED')
        finally:source.close();target.close()
        if signature(journal)!=before:raise ValueError('JOURNAL_CHANGED')
    return copied,index

def capture(paths, output):
    if shutil.disk_usage('/tmp').free<2*1024**3:raise ValueError('TEMP_HEADROOM')
    manifest={'files':[],'pairs':[]}
    with tempfile.TemporaryDirectory(prefix='polymeteo-journal-recovery-') as directory:
        scratch=Path(directory)
        with tarfile.open(fileobj=output,mode='w|gz') as archive:
            def add(path,source):
                member=source.lstrip('/')
                digest=sha(path);archive.add(path,arcname=member,recursive=False)
                manifest['files'].append({'source':source,'member':member,'sha256':digest,'bytes':path.stat().st_size})
            for name in paths:
                path=Path(name)
                if path.parent!=BASE/'edge_receipt_v1' or not path.name.startswith('journal_') or path.suffix!='.jsonl':
                    raise ValueError('UNEXPECTED_HISTORICAL_PATH')
                before=signature(path)
                copied=scratch/path.name;shutil.copyfile(path,copied)
                if signature(path)!=before or sha(path)!=sha(copied):raise ValueError('HISTORY_CHANGED')
                add(copied,str(path))
            for name in ('lifecycle.jsonl','receipts.jsonl'):
                journal=BASE/'source_lead_shadow_v1'/name
                copied,index=snapshot_pair(journal,scratch)
                add(copied,str(journal));add(index,str(journal)+'.append.sqlite')
                manifest['pairs'].append({'journal':str(journal),'index':str(journal)+'.append.sqlite','pending':0})
            body=json.dumps(manifest).encode();info=tarfile.TarInfo('manifest.json');info.size=len(body);info.mode=0o600
            archive.addfile(info,io.BytesIO(body))

if __name__=='__main__':capture(json.load(sys.stdin),sys.stdout.buffer)
