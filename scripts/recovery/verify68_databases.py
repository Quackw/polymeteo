"""Verify an existing server68 database archive offline, in an isolated temp folder."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile

def verify(path):
    checked=[]
    with tarfile.open(path,'r:gz') as archive:
        manifest=json.load(archive.extractfile('manifest.json'))
        rows=manifest['databases']
        if manifest['errors'] or not rows:raise ValueError('INCOMPLETE_MANIFEST')
        if len({r['source'] for r in rows})!=len(rows):raise ValueError('DUPLICATE_SOURCE')
        for row in rows:
            with tempfile.TemporaryDirectory(prefix='verify-polymeteo-') as folder:
                target=Path(folder)/'restored.sqlite'
                with archive.extractfile(row['member']) as inp,target.open('xb') as out:shutil.copyfileobj(inp,out)
                with target.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
                if digest!=row['sha256'] or target.stat().st_size!=row['bytes']:raise ValueError('HASH_MISMATCH')
                db=sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)
                try:
                    if db.execute('pragma integrity_check').fetchall()!=[('ok',)]:raise ValueError('INTEGRITY_FAILED')
                finally:db.close()
                checked.append(row['source'])
    return {'status':'VERIFIED_SQLITE_SNAPSHOTS','count':len(checked),'sources':checked,'network_used':False}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path);args=parser.parse_args()
    print(json.dumps(verify(args.archive),indent=2))
