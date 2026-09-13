"""Bounded-memory, recoverable exact-line deduplication for append-only JSONL."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3


def signature(path):
    s=path.stat()
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]


def key(line):
    return hashlib.sha256(line.encode('utf-8')).hexdigest()


def append_unique(source: Path, destination: Path, *, fault=None) -> int:
    """No source changes; sidecars adjacent to destination. Exclusive writer lock.

    Index stores byte locations; exact journal text resolves every hash match.
    Pending bytes are committed before file I/O and completed after interruption.
    Unexpected external edits force streaming index rebuild or fail closed.
    """
    source,destination=Path(source),Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with open(str(destination)+'.append.lock','a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        destination.touch(exist_ok=True) if not destination.exists() else None
        db=sqlite3.connect(str(destination)+'.append.sqlite',timeout=5)
        try:
            db.execute('PRAGMA cache_size=-2048')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('CREATE TABLE IF NOT EXISTS line_offsets (hash TEXT, offset INTEGER, length INTEGER, PRIMARY KEY(hash,offset)) WITHOUT ROWID')
            db.execute('CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY, value TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY, offset INTEGER, payload BLOB, identity TEXT)')
            db.commit()
            pending=db.execute('SELECT offset,payload,identity FROM pending WHERE id=1').fetchone()
            if pending:
                offset,payload,identity=pending
                before=json.loads(identity);now=signature(destination)
                if now[:2]!=before[:2] or not offset<=now[2]<=offset+len(payload):
                    raise ValueError('append_recovery_destination_changed')
                with destination.open('r+b') as output:
                    output.seek(offset);tail=output.read(len(payload)+1)
                    if not payload.startswith(tail):raise ValueError('append_recovery_tail_conflict')
                    output.seek(0,2);output.write(payload[len(tail):]);output.flush();os.fsync(output.fileno())
                for line in payload.decode('utf-8').splitlines():
                    db.execute('INSERT OR IGNORE INTO line_offsets VALUES (?,?,?)',(key(line),offset,len(payload)))
                db.execute('INSERT OR REPLACE INTO meta VALUES (1,?)',(json.dumps(signature(destination)),))
                db.execute('DELETE FROM pending');db.commit()
            recorded=db.execute('SELECT value FROM meta WHERE id=1').fetchone()
            version=db.execute('SELECT value FROM meta WHERE id=2').fetchone()
            if version != ('offset_v1',): recorded=None
            if not recorded or json.loads(recorded[0])!=signature(destination):
                before=signature(destination)
                db.execute('DELETE FROM line_offsets')
                with destination.open('rb') as stream:
                    offset=0
                    for raw in stream:
                        if not raw.endswith(b'\n'):raise ValueError('append_incomplete_external_record')
                        for line in raw.decode('utf-8',errors='replace').splitlines():
                            if line:db.execute('INSERT OR IGNORE INTO line_offsets VALUES (?,?,?)',(key(line),offset,len(raw)))
                        offset+=len(raw)
                if before!=signature(destination):raise ValueError('append_index_input_changed')
                db.execute('INSERT OR REPLACE INTO meta VALUES (1,?)',(json.dumps(before),))
                db.execute("INSERT OR REPLACE INTO meta VALUES (2,'offset_v1')");db.commit()
            appended=0
            with source.open('r',encoding='utf-8',errors='replace') as incoming:
                for raw in incoming:
                    for line in raw.splitlines():
                        if not line:continue
                        matches=db.execute('SELECT offset,length FROM line_offsets WHERE hash=?',(key(line),))
                        exists=False
                        with destination.open('rb') as existing:
                            for offset,length in matches:
                                existing.seek(offset)
                                if line in existing.read(length).decode('utf-8',errors='replace').splitlines():
                                    exists=True;break
                        if exists:continue
                        payload=(line+'\n').encode('utf-8');before=signature(destination)
                        db.execute('INSERT INTO pending VALUES (1,?,?,?)',(before[2],payload,json.dumps(before)));db.commit()
                        if fault:fault('prepared')
                        with destination.open('ab') as output:
                            output.write(payload);output.flush();os.fsync(output.fileno())
                        if fault:fault('written')
                        db.execute('INSERT INTO line_offsets VALUES (?,?,?)',(key(line),before[2],len(payload)))
                        db.execute('INSERT OR REPLACE INTO meta VALUES (1,?)',(json.dumps(signature(destination)),))
                        db.execute('DELETE FROM pending');db.commit();appended+=1
            return appended
        finally:
            db.close()
