"""Bounded research history of raw-bound airport reports, independent of market day."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.current_airport_observation_v1 import airport_observation

RETENTION_DAYS = 120


def normalize(envelope, zones, as_of):
    station = envelope.get('station')
    if station not in zones:
        return None
    row = airport_observation(envelope, station, envelope.get('local_date'), as_of, zones[station])
    if row is None:
        return None
    return dict(station=station, local_date=row['local_date'], source=row['source'],
                observed_at_utc=row['observation_utc'], received_at_utc=row['received_at_utc'],
                temperature_c=row['temperature_c'], source_observation_id=row['source_observation_id'],
                raw_metar=row['raw_metar'], settlement_authorized=False)


def append(path, envelopes, zones, as_of):
    """First local receipt wins; corrections remain distinct; no market state writes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cutoff = (datetime.fromisoformat(as_of.replace('Z', '+00:00')) - timedelta(days=RETENTION_DAYS)).isoformat()
    accepted = rejected = inserted = 0
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute('PRAGMA max_page_count=65536')
        db.execute('CREATE TABLE IF NOT EXISTS observations (id TEXT PRIMARY KEY, station TEXT NOT NULL, day TEXT NOT NULL, observed TEXT NOT NULL, received TEXT NOT NULL, body TEXT NOT NULL)')
        db.execute('CREATE INDEX IF NOT EXISTS observation_time ON observations(observed)')
        db.execute('DELETE FROM observations WHERE observed < ?', (cutoff,))
        for envelope in envelopes:
            row = normalize(envelope, zones, as_of)
            if row is None:
                rejected += 1
                continue
            if row['observed_at_utc'] < cutoff:
                rejected += 1
                continue
            accepted += 1
            ident = hashlib.sha256((row['station'] + ':' + row['source_observation_id']).encode()).hexdigest()
            inserted += db.execute('INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?)',
                (ident, row['station'], row['local_date'], row['observed_at_utc'], row['received_at_utc'],
                 json.dumps(row, sort_keys=True, allow_nan=False))).rowcount
    return dict(status='RECORDED', accepted=accepted, inserted=inserted, rejected=rejected,
                retention_days=RETENTION_DAYS, decision_influence=False)


def validate_saved(row, zones, as_of):
    """Recheck raw identity when consuming a history export for labels only."""
    from core.raw_metar_binding_v1 import bind
    station = row.get('station')
    if station not in zones or row.get('source') != 'aviationweather_metar':
        return False
    proof = bind({'raw': row.get('raw_metar')}, observation_id=row.get('source_observation_id'),
                 received_at=row.get('received_at_utc'), station=station, day=row.get('local_date'),
                 timezone_name=zones[station], cutoff=as_of)
    return (proof['status'] == 'PROVEN' and proof['temperature_c'] == row.get('temperature_c')
            and proof['observed_at'] == row.get('observed_at_utc'))
