"""Derived indexes only; source observations/probes/outcomes remain intact."""
import json


def ensure_schema(db):
    if db.in_transaction:raise ValueError('history_index_requires_committed_state')
    db.executescript('''
CREATE TABLE IF NOT EXISTS observation_clock_v1(id TEXT PRIMARY KEY, ready REAL NOT NULL);
CREATE INDEX IF NOT EXISTS observation_clock_ready_v1 ON observation_clock_v1(ready);
CREATE TABLE IF NOT EXISTS expired_probe_checked_v1(id TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS observation_clock_update_v1 AFTER UPDATE ON observations BEGIN DELETE FROM observation_clock_v1 WHERE id=OLD.id OR id=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS observation_clock_delete_v1 AFTER DELETE ON observations BEGIN DELETE FROM observation_clock_v1 WHERE id=OLD.id; END;
CREATE TRIGGER IF NOT EXISTS observation_clock_insert_v1 AFTER INSERT ON observations BEGIN DELETE FROM observation_clock_v1 WHERE id=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS expired_probe_update_v1 AFTER UPDATE ON probes BEGIN DELETE FROM expired_probe_checked_v1 WHERE id=OLD.id OR id=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS expired_probe_insert_v1 AFTER INSERT ON probes BEGIN DELETE FROM expired_probe_checked_v1 WHERE id=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS expired_probe_delete_v1 AFTER DELETE ON probes BEGIN DELETE FROM expired_probe_checked_v1 WHERE id=OLD.id; END;
CREATE TRIGGER IF NOT EXISTS expired_outcome_delete_v1 AFTER DELETE ON outcomes BEGIN DELETE FROM expired_probe_checked_v1; END;
CREATE TRIGGER IF NOT EXISTS expired_outcome_update_v1 AFTER UPDATE ON outcomes BEGIN DELETE FROM expired_probe_checked_v1; END;
''')


def prepare_observation_clock(db, epoch):
    # Missing clock entries are bootstrap/new/corrected observations only.
    for oid,body in db.execute('SELECT o.id,o.body FROM observations o LEFT JOIN observation_clock_v1 c ON c.id=o.id WHERE c.id IS NULL'):
        ready=epoch(json.loads(body)['ready']) or 0
        db.execute('INSERT OR REPLACE INTO observation_clock_v1 VALUES (?,?)',(oid,ready))
    db.commit()


def recent_observations(db,cutoff,epoch,station=None):
    prepare_observation_clock(db, epoch)
    # Preserve original observation row order, including ties in ready time.
    if station is None:
        query = 'SELECT o.body FROM observations o JOIN observation_clock_v1 c ON o.id=c.id WHERE c.ready>=? ORDER BY o.rowid'
        args = (cutoff,)
    else:
        query = 'SELECT o.body FROM observations o JOIN observation_clock_v1 c ON o.id=c.id WHERE c.ready>=? AND o.station=? ORDER BY o.rowid'
        args = (cutoff, station)
    return [json.loads(b) for b, in db.execute(query,args)]


def expired_unchecked(db,cutoff):
    return db.execute('SELECT p.id,p.body FROM probes p LEFT JOIN expired_probe_checked_v1 c ON c.id=p.id WHERE p.ready<=? AND c.id IS NULL ORDER BY p.rowid',(cutoff,))


def mark_expired_checked(db,pid):
    db.execute('INSERT OR IGNORE INTO expired_probe_checked_v1 VALUES (?)',(pid,))
