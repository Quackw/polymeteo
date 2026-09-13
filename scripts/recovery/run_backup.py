"""One-shot, read-only server export; fresh local directory, fail-closed receipts."""
import argparse
import fcntl
import gzip
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAPER = '/opt/weather-hunt/state/server68/outputs/ten_city_paper_executor_v1/paper.sqlite'

def remote(host, code, path):
    temporary = path.with_suffix(path.suffix + '.partial')
    with temporary.open('xb') as output:
        result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
            host, 'nice -n 19 ionice -c 3 python3 -'], input=code.encode(), stdout=output,
            stderr=subprocess.PIPE, timeout=1800)
    if result.returncode:
        raise RuntimeError('REMOTE_EXPORT_FAILED:' + host + ':' + str(result.returncode))
    temporary.rename(path)

def paper_paths(path):
    db = sqlite3.connect(':memory:')
    db.deserialize(gzip.decompress(path.read_bytes()))
    if db.execute('pragma integrity_check').fetchone()[0] != 'ok':
        raise ValueError('SQLITE_INTEGRITY_FAILED')
    found = set()
    def walk(value):
        if isinstance(value, dict):
            target = value.get('path')
            if isinstance(target, str) and target.startswith('/opt/'):
                # Only weather evidence, never arbitrary source paths or credentials.
                if not target.startswith('/opt/weather-hunt/') or not target.endswith('.json.gz'):
                    raise ValueError('UNEXPECTED_EVIDENCE_PATH')
                if '..' in Path(target).parts:
                    raise ValueError('UNSAFE_EVIDENCE_PATH')
                found.add(target)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    for evidence, report in db.execute('select evidence,report from generations'):
        walk(json.loads(gzip.decompress(evidence)))
        walk(json.loads(report))
    db.close()
    if not found:
        raise ValueError('NO_EXTERNAL_EVIDENCE')
    return sorted(found)

def run(base):
    base.mkdir(parents=True, exist_ok=True)
    with (base / '.backup-run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if shutil.disk_usage(base).free < 10 * 1024**3:
            raise RuntimeError('LESS_THAN_10_GIB_FREE')
        destination = base / datetime.now(timezone.utc).strftime('verified-%Y%m%dT%H%M%S.%fZ')
        destination.mkdir(mode=0o700)
        receipt = dict(status='RUNNING', started_at=datetime.now(timezone.utc).isoformat(),
                       cross_file_atomic=False, automatic_deletion=False, phases=[])
        def save():
            (destination / 'receipt.json').write_text(json.dumps(receipt, indent=2))
        def phase(name):
            receipt['phases'].append(name); save(); print(name, flush=True)
        save()
        try:
            # Preserve exact tools used for this run beside the copied data.
            for name in ('run_backup.py', 'capture174.py', 'verify174.py', 'verify_paper_kit.py'):
                shutil.copyfile(HERE / name, destination / name)
            phase('CAPTURE_PAPER_DATABASE')
            code = '''import sqlite3,gzip,sys,time
from pathlib import Path
assert Path('/opt/weather-hunt/new-chat').is_dir()
src=sqlite3.connect('file:''' + PAPER + '''?mode=ro',uri=True,timeout=2)
dst=sqlite3.connect(':memory:');started=time.monotonic()
def progress(status,remaining,total):
 if total*4096>128*1024*1024:raise RuntimeError('PAPER_DB_SIZE_LIMIT')
 if time.monotonic()-started>30:raise TimeoutError('SQLITE_BACKUP_TIMEOUT')
src.backup(dst,pages=128,progress=progress,sleep=.05)
assert dst.execute('pragma quick_check').fetchone()[0]=='ok'
sys.stdout.buffer.write(gzip.compress(dst.serialize(),compresslevel=1,mtime=0))
'''
            remote('root@68.183.9.4', code, destination / 'paper-consistent.sqlite.gz')
            paths = paper_paths(destination / 'paper-consistent.sqlite.gz')
            (destination / 'paper-reference-paths.json').write_text(json.dumps(paths))
            phase('CAPTURE_PAPER_EVIDENCE')
            code = 'import tarfile,sys\nwith tarfile.open(fileobj=sys.stdout.buffer,mode="w|") as t:\n'
            code += ' for name in ' + repr(paths) + ':t.add(name,arcname=name.lstrip("/"),recursive=False)\n'
            remote('root@68.183.9.4', code, destination / 'paper-evidence.tar')
            phase('CAPTURE_SERVER174')
            remote('root@174.138.0.113', (HERE / 'capture174.py').read_text(),
                   destination / 'server174-data.tar.gz')
            for name in ('verify_paper_kit.py', 'verify174.py'):
                phase('VERIFY_' + name)
                with (destination / (name + '.log')).open('w') as log:
                    subprocess.run([sys.executable, str(HERE / name), '--backup-dir', str(destination)],
                                   stdout=log, stderr=log, check=True, timeout=1800)
            manifest = {}
            for path in destination.iterdir():
                if path.name == 'receipt.json' or not path.is_file():
                    continue
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for chunk in iter(lambda: stream.read(1024*1024), b''):
                        digest.update(chunk)
                manifest[path.name] = digest.hexdigest()
            (destination / 'files-sha256.json').write_text(json.dumps(manifest, indent=2))
            receipt.update(status='VERIFIED_SELECTED_SCOPE', finished_at=datetime.now(timezone.utc).isoformat(),
                           scope='paper database + direct references; server174 data JSON/JSONL depth2')
            save()
            print(json.dumps(dict(status=receipt['status'], directory=str(destination))))
        except Exception as error:
            receipt.update(status='FAILED', error=type(error).__name__, detail=str(error))
            save()
            raise
        return destination

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--backup-root', type=Path, default=ROOT/'backups')
    run(parser.parse_args().backup_root.resolve())
