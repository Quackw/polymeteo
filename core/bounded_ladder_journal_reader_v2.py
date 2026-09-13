"""Verify committed ladder generations on disk before yielding logical rows.

Compatible with temperature_ladder_context_journal_v1. Keeps a single row in
memory; SQLite spools the generation. No unverified row or advanced cursor is
exposed, including when a caller stops consuming a generation early.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

SCHEMA = 'temperature_ladder_context_journal_v1'
CONTEXT_FIELDS = {'weather_facts', 'event_source_contract'}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def iter_decoded_jsonl_range(path: Path, *, start_offset=0, stop_offset=None,
                             max_record_bytes=8*1024*1024):
    if not path.exists():
        return
    limit = min(path.stat().st_size, stop_offset) if stop_offset is not None else path.stat().st_size
    safe = min(max(start_offset, 0), limit)
    with tempfile.TemporaryDirectory(prefix='polymeteo-verified-generation-') as directory:
        db = sqlite3.connect(str(Path(directory)/'generation.sqlite'))
        try:
            db.execute('PRAGMA cache_size=-512'); db.execute('PRAGMA temp_store=FILE')
            db.execute('PRAGMA journal_mode=OFF')
            db.execute('CREATE TABLE contexts (field TEXT, digest TEXT, payload BLOB, PRIMARY KEY(field,digest))')
            db.execute('CREATE TABLE books (idx INTEGER PRIMARY KEY, body BLOB, refs BLOB)')
            generation = None; physical = 0; generation_start = safe

            def restored():
                expected = 0
                for index, body, refs in db.execute('SELECT idx,body,refs FROM books ORDER BY idx'):
                    if index != expected:
                        raise ValueError('book_row_index_mismatch')
                    expected += 1
                    row = json.loads(body)
                    for field, digest in json.loads(refs).items():
                        found = db.execute('SELECT payload FROM contexts WHERE field=? AND digest=?', (field,str(digest))).fetchone()
                        if found is None:
                            raise ValueError('book_context_missing')
                        row[field] = json.loads(found[0])
                    yield row

            with path.open('rb') as stream:
                stream.seek(safe)
                while stream.tell() < limit:
                    line_start = stream.tell(); raw = stream.readline(max_record_bytes+1); end = stream.tell()
                    if len(raw) > max_record_bytes:
                        raise ValueError('record_exceeds_bounded_reader_limit')
                    if not raw or end > limit or not raw.endswith(b'\n'):
                        break
                    try:
                        record = json.loads(raw)
                    except (ValueError, UnicodeDecodeError):
                        record = None
                    if not isinstance(record, dict):
                        if generation is not None:
                            raise ValueError('compact_generation_invalid_json')
                        safe = end
                        yield None, safe, len(raw)
                        continue
                    if record.get('schema_version') != SCHEMA:
                        if generation is not None:
                            raise ValueError('compact_generation_interleaved_legacy_row')
                        safe = end
                        yield record, safe, len(raw)
                        continue
                    identifier = str(record.get('generation_id') or '')
                    if not identifier:
                        raise ValueError('generation_identity_mismatch')
                    if generation is None:
                        generation = identifier; generation_start = line_start
                    if identifier != generation:
                        raise ValueError('generation_identity_mismatch')
                    physical += len(raw)
                    kind = record.get('record_type')
                    if kind == 'context':
                        field = str(record.get('context_type') or ''); digest = str(record.get('context_sha256') or '')
                        payload = canonical(record.get('payload'))
                        if field not in CONTEXT_FIELDS or hashlib.sha256(payload).hexdigest() != digest:
                            raise ValueError('context_integrity_mismatch')
                        old = db.execute('SELECT payload FROM contexts WHERE field=? AND digest=?', (field,digest)).fetchone()
                        if old and old[0] != payload:
                            raise ValueError('context_duplicate_mismatch')
                        db.execute('INSERT OR IGNORE INTO contexts VALUES (?,?,?)', (field,digest,payload))
                    elif kind == 'book':
                        body, refs = record.get('row'), record.get('context_refs')
                        if not isinstance(body,dict) or not isinstance(refs,dict):
                            raise ValueError('book_record_invalid')
                        # Preserve the existing rule that references must already exist.
                        for field,digest in refs.items():
                            if db.execute('SELECT 1 FROM contexts WHERE field=? AND digest=?', (field,str(digest))).fetchone() is None:
                                raise ValueError('book_context_missing')
                        try:
                            db.execute('INSERT INTO books VALUES (?,?,?)', (int(record.get('row_index',-1)),canonical(body),canonical(refs)))
                        except (sqlite3.IntegrityError, TypeError, ValueError) as exc:
                            raise ValueError('book_row_index_mismatch') from exc
                    elif kind == 'commit':
                        digest = hashlib.sha256(); count = 0
                        for row in restored():
                            digest.update(canonical(row));digest.update(b'\n');count += 1
                        if count != record.get('row_count') or digest.hexdigest() != record.get('rows_sha256'):
                            raise ValueError('generation_rows_hash_mismatch')
                        if count == 0:
                            yield None, end, physical
                        else:
                            for index,row in enumerate(restored()):
                                last = index == count-1
                                yield row, end if last else generation_start, physical if last else 0
                        safe = end;generation = None;physical = 0
                        db.execute('DELETE FROM books');db.execute('DELETE FROM contexts');db.commit()
                    else:
                        raise ValueError('unknown_record_type')
        finally:
            db.close()
