from pathlib import Path
import sqlite3
import pytest
from core.indexed_jsonl_append_v1 import append_unique


def test_exact_dedup_and_repeat(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst'
    dst.write_text('a\na\nb\n');src.write_text('b\nc\nc\nd\n')
    assert append_unique(src,dst)==2
    assert dst.read_text()=='a\na\nb\nc\nd\n'
    assert append_unique(src,dst)==0


@pytest.mark.parametrize('stage',['prepared','written'])
def test_recovery_without_loss_or_duplicates(tmp_path,stage):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('first\nsecond\n')
    def fault(at):
        if at==stage:raise RuntimeError('crash')
    with pytest.raises(RuntimeError):append_unique(src,dst,fault=fault)
    append_unique(src,dst)
    assert dst.read_text()=='first\nsecond\n'
    assert append_unique(src,dst)==0


def test_partial_own_write_recovered(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('abcdef\n')
    def fault(at):raise RuntimeError()
    with pytest.raises(RuntimeError):append_unique(src,dst,fault=fault)
    dst.write_bytes(b'abc')
    append_unique(src,dst)
    assert dst.read_bytes()==b'abcdef\n'


def test_external_conflict_preserved(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('abcdef\n')
    def fault(at):raise RuntimeError()
    with pytest.raises(RuntimeError):append_unique(src,dst,fault=fault)
    dst.write_bytes(b'wrong')
    with pytest.raises(ValueError,match='tail_conflict'):append_unique(src,dst)
    assert dst.read_bytes()==b'wrong'


def test_external_rewrite_rebuilds_index(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('a\nb\n')
    append_unique(src,dst);dst.write_text('c\n')
    assert append_unique(src,dst)==2
    assert dst.read_text()=='c\na\nb\n'


def test_incomplete_external_line_not_modified(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('new\n');dst.write_text('partial')
    with pytest.raises(ValueError,match='incomplete'):append_unique(src,dst)
    assert dst.read_text()=='partial'


@pytest.mark.parametrize('stage',['prepared','written'])
def test_process_death_recovery(tmp_path,stage):
    import subprocess,sys
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('a\nb\n')
    script='from pathlib import Path; import os; from core.indexed_jsonl_append_v1 import append_unique; append_unique(Path(__import__("sys").argv[1]),Path(__import__("sys").argv[2]),fault=lambda at: os._exit(77) if at==__import__("sys").argv[3] else None)'
    p=subprocess.run([sys.executable,'-c',script,str(src),str(dst),stage])
    assert p.returncode==77
    append_unique(src,dst)
    assert dst.read_text()=='a\nb\n'


def test_concurrent_writers(tmp_path):
    import subprocess,sys
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text(''.join(f'{i}\n' for i in range(30)))
    script='from pathlib import Path; import sys; from core.indexed_jsonl_append_v1 import append_unique; append_unique(Path(sys.argv[1]),Path(sys.argv[2]))'
    ps=[subprocess.Popen([sys.executable,'-c',script,str(src),str(dst)]) for _ in range(3)]
    assert [p.wait(timeout=20) for p in ps]==[0,0,0]
    assert dst.read_bytes()==src.read_bytes()


def test_corrupt_index_fails_without_touching_journal(tmp_path):
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_text('a\n');append_unique(src,dst)
    Path(str(dst)+'.append.sqlite').write_bytes(b'corrupt')
    src.write_text('b\n')
    with pytest.raises(sqlite3.DatabaseError):append_unique(src,dst)
    assert dst.read_text()=='a\n'


def test_hash_collision_uses_exact_journal_text(tmp_path,monkeypatch):
    import core.indexed_jsonl_append_v1 as module
    monkeypatch.setattr(module,'key',lambda line:'collision')
    src=tmp_path/'src';dst=tmp_path/'dst';dst.write_text('old\n');src.write_text('old\nnew\nnew\nother\n')
    assert append_unique(src,dst)==2
    assert dst.read_text()=='old\nnew\nother\n'
    assert append_unique(src,dst)==0
