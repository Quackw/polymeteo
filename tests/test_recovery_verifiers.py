import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class RecoveryVerifierTests(unittest.TestCase):
    def verify(self, name, root):
        return subprocess.run([sys.executable, str(ROOT/'scripts/recovery'/name),
                               '--backup-dir', str(root)], capture_output=True).returncode

    def test_174_rejects_corrupted_or_missing_content(self):
        for kind in ('valid', 'bad_hash', 'missing', 'skipped'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as d:
                p = Path(d); raw=b'{"temperature":21}'
                row=dict(path='/opt/polymeteo_executor/data/example.json', bytes=len(raw),
                         status='SKIPPED_LARGE_JSON' if kind=='skipped' else 'VERIFIED_JSON',
                         sha256='0'*64 if kind=='bad_hash' else hashlib.sha256(raw).hexdigest())
                with tarfile.open(p/'server174-data.tar.gz','w:gz') as t:
                    entries={'capture-manifest.json':json.dumps({'files':[row]}).encode()}
                    if kind!='missing':entries[row['path'].lstrip('/')]=raw
                    for name, body in entries.items():
                        info=tarfile.TarInfo(name);info.size=len(body);t.addfile(info,io.BytesIO(body))
                self.assertEqual(self.verify('verify174.py',p)==0,kind=='valid')

    def test_paper_rejects_wrong_hash_and_missing_file(self):
        for kind in ('valid','bad_hash','missing','unhashed'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as d:
                p=Path(d);raw=b'{"temperature":21}';packed=gzip.compress(raw)
                ref={'path':'/opt/weather-hunt/example.json.gz'}
                if kind!='unhashed':ref['gzip_sha256']='0'*64 if kind=='bad_hash' else hashlib.sha256(packed).hexdigest()
                db=sqlite3.connect(':memory:');db.execute('create table generations(evidence blob,report text)')
                db.execute('insert into generations values(?,?)',(gzip.compress(json.dumps(ref).encode()),'{}'));db.commit()
                (p/'paper-consistent.sqlite.gz').write_bytes(gzip.compress(db.serialize()));db.close()
                with tarfile.open(p/'paper-evidence.tar','w') as t:
                    if kind!='missing':
                        info=tarfile.TarInfo(ref['path'].lstrip('/'));info.size=len(packed);t.addfile(info,io.BytesIO(packed))
                self.assertEqual(self.verify('verify_paper_kit.py',p)==0,kind=='valid')

if __name__=='__main__':unittest.main()
