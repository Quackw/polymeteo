"""Cache an exact fold of immutable run rows; invalidate on edits/deletes."""
import json


def summarize(db,initial,fold):
    if db.in_transaction:
        raise ValueError('summary_requires_committed_runs')
    db.executescript('''
CREATE TABLE IF NOT EXISTS run_summary_cache_v1 (id INTEGER PRIMARY KEY, cursor INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS run_summary_update_v1 AFTER UPDATE ON runs BEGIN DELETE FROM run_summary_cache_v1; END;
CREATE TRIGGER IF NOT EXISTS run_summary_delete_v1 AFTER DELETE ON runs BEGIN DELETE FROM run_summary_cache_v1; END;
CREATE TRIGGER IF NOT EXISTS run_summary_insert_v1 AFTER INSERT ON runs WHEN NEW.rowid <= COALESCE((SELECT cursor FROM run_summary_cache_v1 WHERE id=1),-1) BEGIN DELETE FROM run_summary_cache_v1; END;
''')
    # Keep the snapshot, fold and checkpoint within the same transaction.
    db.execute('BEGIN IMMEDIATE')
    try:
        cached=db.execute('SELECT cursor,body FROM run_summary_cache_v1 WHERE id=1').fetchone()
        cursor,summary=(cached[0],json.loads(cached[1])) if cached else (-1,initial())
        processed=0
        for rid,body in db.execute('SELECT rowid,body FROM runs WHERE rowid>? ORDER BY rowid',(cursor,)):
            fold(summary,body);cursor=rid;processed+=1
        db.execute('INSERT OR REPLACE INTO run_summary_cache_v1 VALUES (1,?,?)',(cursor,json.dumps(summary,separators=(',',':'))))
        db.commit();return summary,processed
    except BaseException:
        db.rollback();raise
