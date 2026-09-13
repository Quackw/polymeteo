"""Bounded diagnostic report store; no forecasts, wallet or network ownership."""
import gzip,hashlib,json,sqlite3,os
from pathlib import Path

def record(directory, report, *, max_rows=2000):
    raw=json.dumps(report,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    identity={k:v for k,v in report.items() if k!='generated_at_utc'}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    if len(raw)>2_000_000:raise ValueError('REPORT_TOO_LARGE')
    p=Path(directory)/'diagnostic.sqlite'
    with sqlite3.connect(p,timeout=2) as db:
        db.execute('PRAGMA max_page_count=16384')
        db.execute('CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at TEXT,body BLOB)')
        db.execute('CREATE TABLE IF NOT EXISTS archive_usage(id INTEGER PRIMARY KEY,bytes INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO archive_usage VALUES(1,0)')
        exists=db.execute('SELECT 1 FROM runs WHERE id=?',(key,)).fetchone()
        if not exists:
            expired=db.execute('SELECT id,at,body FROM runs ORDER BY at DESC,id DESC LIMIT -1 OFFSET ?',(max_rows-1,)).fetchall()
            archive=Path(directory)/'sealed_reports'
            for old_id,old_at,body in expired:
                archive.mkdir(exist_ok=True)
                dest=archive/(old_id+'.json.gz')
                used=db.execute('SELECT bytes FROM archive_usage WHERE id=1').fetchone()[0]
                if used+len(body)>1024**3:raise ValueError('ARCHIVE_BUDGET_EXHAUSTED_PRESERVING_HOT_ROWS')
                if dest.exists():
                    if dest.read_bytes()!=body:raise ValueError('ARCHIVE_CONFLICT')
                else:
                    tmp=dest.with_suffix('.tmp')
                    with tmp.open('wb') as f:
                        f.write(body);f.flush();os.fsync(f.fileno())
                    if gzip.decompress(tmp.read_bytes())!=gzip.decompress(body):raise ValueError('ARCHIVE_VERIFICATION_FAILED')
                    tmp.replace(dest)
                    fd=os.open(str(archive),os.O_RDONLY)
                    try:os.fsync(fd)
                    finally:os.close(fd)
                db.execute('UPDATE archive_usage SET bytes=bytes+? WHERE id=1',(len(body),))
                db.execute('DELETE FROM runs WHERE id=?',(old_id,))
            db.execute('INSERT INTO runs VALUES(?,?,?)',(key,report['generated_at_utc'],gzip.compress(raw,mtime=0)))
        return {'record_id':key,'duplicate':bool(exists),'retained_rows':db.execute('SELECT count(*) FROM runs').fetchone()[0], 'retention':'hot_window_plus_verified_sealed_reports'}
