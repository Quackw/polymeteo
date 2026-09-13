import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('capture68',Path(__file__).resolve().parents[1]/'scripts/recovery/capture68_databases.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)

class Recovery68Tests(unittest.TestCase):
    def test_wal_committed_rows_are_in_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            old=worker.BASE;worker.BASE=Path(folder)
            try:
                source=Path(folder)/'live.sqlite';db=sqlite3.connect(source)
                db.execute('pragma journal_mode=wal');db.execute('create table evidence(value)')
                db.execute('insert into evidence values (42)');db.commit()
                stream=io.BytesIO();result=worker.capture([str(source)],stream)
                self.assertEqual(result['errors'],[])
                with tarfile.open(fileobj=io.BytesIO(stream.getvalue()),mode='r:gz') as archive:
                    target=Path(folder)/'restored.sqlite'
                    target.write_bytes(archive.extractfile('databases/000.sqlite').read())
                    restored=sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)
                    self.assertEqual(restored.execute('select value from evidence').fetchall(),[(42,)])
                    restored.close()
                db.close()
            finally:worker.BASE=old

    def test_missing_source_fails_without_creating_source(self):
        with tempfile.TemporaryDirectory() as folder:
            old=worker.BASE;worker.BASE=Path(folder)
            try:
                source=Path(folder)/'missing.sqlite';stream=io.BytesIO()
                result=worker.capture([str(source)],stream)
                self.assertEqual(len(result['errors']),1)
                self.assertFalse(source.exists())
            finally:worker.BASE=old

if __name__=='__main__':unittest.main()
