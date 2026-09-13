"""Close frozen v1 paper positions in an overlay; never write their source DB."""
from datetime import datetime, timezone
import fcntl
import gzip
import json
import sqlite3
from zoneinfo import ZoneInfo

from core.free_market_model_v2 import fingerprint, utc
from core.free_paper_strategies_v1 import closeout, require
from work.run_free_paper_strategies_v1 import CODE, bounded, digest, encoded, portfolio, read_cases, save_input


def maintain(root, output, policy, identity, transport, now=None):
    now = now or datetime.now(timezone.utc)
    source = root/'outputs/free_paper_strategies_v1'
    path = source/'evidence.sqlite'
    frozen_policy_raw, frozen_policy = bounded(root/'config/free_paper_strategies_v1.json', 100000)
    code = {name: digest((root/name).read_bytes()) for name in CODE}
    frozen_identity = fingerprint(dict(code=code, policy_sha256=digest(frozen_policy_raw)))
    require(frozen_identity == policy['legacy_identity'], 'legacy_code_or_policy_changed')
    with (source/'run.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        require(path.stat().st_size <= policy['max_legacy_input_bytes'], 'legacy_size_limit')
        raw = path.read_bytes()
        require(len(raw) <= policy['max_legacy_input_bytes'], 'legacy_size_limit')
        origin_sha = digest(raw)
        with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as original:
            meta = dict(original.execute('SELECT key,value FROM meta'))
            require(meta['identity'] == frozen_identity, 'legacy_origin_identity_mismatch')
            rows = read_cases(original)
        require(digest(path.read_bytes()) == origin_sha, 'legacy_changed_during_read')
    origin = dict(identity=frozen_identity, database_sha256=origin_sha, database_bytes=len(raw),
        epoch_utc=meta['epoch'], original_case_count=len(rows))
    overlay_identity = fingerprint(dict(writer_identity=identity, origin=origin))
    with sqlite3.connect(output/'legacy_v1_closeouts.sqlite') as db:
        db.execute('PRAGMA busy_timeout=5000')
        db.execute('PRAGMA max_page_count=32768')  # 128 MiB at the default 4 KiB page.
        db.executescript('''
          CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
          CREATE TABLE IF NOT EXISTS updates (id TEXT PRIMARY KEY, source_case_sha TEXT, body BLOB);
          CREATE TABLE IF NOT EXISTS inputs (sha TEXT PRIMARY KEY, receipt TEXT, body BLOB);
        ''')
        db.execute("INSERT OR IGNORE INTO meta VALUES ('identity',?)", (overlay_identity,))
        db.execute("INSERT OR IGNORE INTO meta VALUES ('origin',?)", (encoded(origin).decode(),))
        require(db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()[0] == overlay_identity,
            'legacy_origin_or_writer_changed')
        hashes = {r['id']: digest(encoded(r)) for r in rows}
        updates = {}
        for key, sha, body in db.execute('SELECT id,source_case_sha,body FROM updates'):
            require(hashes.get(key) == sha, 'legacy_case_changed')
            updates[key] = json.loads(gzip.decompress(body))
        effective = [dict(r, **updates.get(r['id'], {})) for r in rows]
        pending = [r for r in effective if r['status'] in {'OPEN_PAPER','PARTIAL_BASKET'}
            and r['local_date'] < now.astimezone(ZoneInfo(r['timezone'])).date().isoformat()]
        pending.sort(key=lambda r:(r.get('last_closeout_check_utc',''), r['decision_at_utc']))
        # Share the existing four-event run budget with the new journal.
        slugs = list(dict.fromkeys(r['event_slug'] for r in pending))[:policy['max_closeout_events_per_run']//2]
        fetched = transport.batch([('event', slug) for slug in slugs])
        checked = closed_count = 0
        for row in effective:
            patch = None
            if row['status'] == 'INTENT_FROZEN':
                require((now-utc(row['decision_at_utc'])).total_seconds() > frozen_policy['maximum_attempt_delay_seconds'],
                    'legacy_attempt_still_in_progress')
                patch = dict(status='UNFILLED', reason='attempt_interrupted_or_expired', fills=[])
            response = fetched.get(('event', row['event_slug'])) if row in pending else None
            if response:
                checked += 1
                patch = dict(last_closeout_check_utc=now.isoformat())
                if response['status'] == 'OK':
                    try:
                        result = closeout(row, response['body'], response['receipt']['received_at_utc'])
                        result['source_sha256'] = save_input(db, response['raw'], response['receipt'])
                        patch.update(status='CLOSED_PAPER', closeout=result)
                        closed_count += 1
                    except (ValueError, KeyError, TypeError) as exc:
                        patch['closeout_pending_reason'] = str(exc)
                else:
                    patch['closeout_pending_reason'] = response['error']
            if patch is not None:
                updates.setdefault(row['id'], {}).update(patch)
                row.update(patch)
                db.execute('INSERT OR REPLACE INTO updates VALUES (?,?,?)',
                    (row['id'], hashes[row['id']], gzip.compress(encoded(updates[row['id']]), mtime=0)))
        db.commit()
    return dict(status='OK', origin=origin, overlay_identity=overlay_identity, checked_positions=checked,
        newly_closed_positions=closed_count, portfolios=portfolio(effective, frozen_policy),
        entry_enabled=False, original_journal_written=False, portfolios_non_additive=True)
