import sqlite3
import pytest
from core.sqlite_run_summary_v1 import summarize


def test_incremental_and_invalidation():
    db=sqlite3.connect(':memory:');db.execute('CREATE TABLE runs(id TEXT PRIMARY KEY,body INTEGER)');db.executemany('INSERT INTO runs VALUES(?,?)',[('a',2),('b',3)]);db.commit()
    initial=lambda:{'sum':0}
    def fold(s,b):s['sum']+=b
    assert summarize(db,initial,fold)==({'sum':5},2)
    assert summarize(db,initial,fold)==({'sum':5},0)
    db.execute("INSERT INTO runs VALUES('c',4)");db.commit()
    assert summarize(db,initial,fold)==({'sum':9},1)
    db.execute("UPDATE runs SET body=7 WHERE id='a'");db.commit()
    assert summarize(db,initial,fold)==({'sum':14},3)
    db.execute("DELETE FROM runs WHERE id='b'");db.commit()
    assert summarize(db,initial,fold)==({'sum':11},2)


def test_failure_does_not_advance_cursor():
    db=sqlite3.connect(':memory:');db.execute('CREATE TABLE runs(body INTEGER)');db.execute('INSERT INTO runs VALUES(1)');db.commit()
    def fail(s,b):raise ValueError('failure')
    with pytest.raises(ValueError):summarize(db,lambda:[],fail)
    assert db.execute('SELECT count(*) FROM run_summary_cache_v1').fetchone()[0]==0
    assert summarize(db,lambda:[],lambda s,b:s.append(b))==([1],1)
