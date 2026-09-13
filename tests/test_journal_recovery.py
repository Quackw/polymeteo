import importlib.util
from pathlib import Path
import tempfile
import unittest
from core.indexed_jsonl_append_v1 import append_unique

spec=importlib.util.spec_from_file_location('capture',Path(__file__).resolve().parents[1]/'scripts/recovery/capture68_journals.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class PairRecoveryTests(unittest.TestCase):
    def test_settled_pair_copies_complete_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);src=root/'src';dst=root/'journal.jsonl';out=root/'out';out.mkdir()
            src.write_text('{"value":1}\n');append_unique(src,dst)
            copied,index=module.snapshot_pair(dst,out)
            self.assertEqual(copied.read_bytes(),dst.read_bytes());self.assertTrue(index.exists())

    def test_pending_write_is_not_accepted_as_settled(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);src=root/'src';dst=root/'journal.jsonl';out=root/'out';out.mkdir()
            src.write_text('{"value":1}\n')
            def fail(stage):raise RuntimeError('interrupted')
            with self.assertRaises(RuntimeError):append_unique(src,dst,fault=fail)
            with self.assertRaisesRegex(ValueError,'PAIR_NOT_SETTLED'):module.snapshot_pair(dst,out)
            self.assertEqual(dst.read_bytes(),b'')

if __name__=='__main__':unittest.main()
