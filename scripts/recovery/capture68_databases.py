"""Remote worker: stdin JSON list, stdout tar.gz; one SQLite backup at a time."""
import gzip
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

BASE = Path('/opt/weather-hunt/state/server68/outputs')

def capture(paths, output):
    manifest = {'kind': 'sqlite-independent-snapshots', 'databases': [], 'errors': []}
    with gzip.GzipFile(fileobj=output, mode='wb', compresslevel=1, mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode='w|') as tar:
            for number, name in enumerate(paths):
                started = time.monotonic()
                try:
                    path = Path(name)
                    if not path.is_relative_to(BASE) or '..' in path.parts or path.suffix != '.sqlite':
                        raise ValueError('UNEXPECTED_SOURCE')
                    if not path.resolve().is_relative_to(BASE.resolve()):
                        raise ValueError('SOURCE_ESCAPES_ROOT')
                    if not path.is_file() or path.stat().st_size > 512*1024**2:
                        raise ValueError('MISSING_OR_TOO_LARGE')
                    if shutil.disk_usage('/tmp').free < 2*1024**3:
                        raise ValueError('TEMP_DISK_HEADROOM')
                    with tempfile.TemporaryDirectory(prefix='polymeteo-recovery-') as scratch:
                        target = Path(scratch)/'snapshot.sqlite'
                        source = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=2)
                        dest = sqlite3.connect(target)
                        try:
                            def progress(status, remaining, total):
                                if time.monotonic()-started > 120:
                                    raise TimeoutError('BACKUP_TIME_LIMIT')
                            source.backup(dest, pages=128, progress=progress, sleep=.05)
                        finally:
                            source.close(); dest.close()
                        digest = hashlib.sha256()
                        with target.open('rb') as f:
                            for chunk in iter(lambda:f.read(1024**2), b''): digest.update(chunk)
                        member = 'databases/'+str(number).zfill(3)+'.sqlite'
                        tar.add(target, arcname=member, recursive=False)
                        manifest['databases'].append({'source':name, 'member':member,
                            'sha256':digest.hexdigest(), 'bytes':target.stat().st_size,
                            'captured_at_unix':time.time()})
                    print('COPIED '+str(number+1)+'/'+str(len(paths)), file=sys.stderr, flush=True)
                    time.sleep(.2)
                except Exception as error:
                    manifest['errors'].append({'source':name,'error':type(error).__name__})
                    print('FAILED '+str(number+1), file=sys.stderr, flush=True)
            body=json.dumps(manifest).encode()
            info=tarfile.TarInfo('manifest.json'); info.size=len(body); info.mode=0o600
            tar.addfile(info,io.BytesIO(body))
    return manifest

if __name__ == '__main__':
    result=capture(json.load(sys.stdin),sys.stdout.buffer)
    raise SystemExit(bool(result['errors']))
