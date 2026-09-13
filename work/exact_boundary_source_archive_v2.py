"""Retain primary bytes with an actual local first-receipt clock, without orders."""
from datetime import datetime, timezone
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from core.exact_boundary_final_probability_v2 import digest, time
from work.run_exact_boundary_cohort_v2 import atomic_write

_CYCLE = ContextVar('exact_source_read_cycle', default=None)


@contextmanager
def source_read_cycle():
    """Share verified immutable source bytes only within one collection pass."""
    token = _CYCLE.set({'receipts': {}, 'json': {}})
    try:
        yield
    finally:
        _CYCLE.reset(token)


def decode_json(raw):
    cache = _CYCLE.get()
    if cache is None:
        return json.loads(raw)
    key = id(raw)
    if key not in cache['json']:
        cache['json'][key] = (raw, json.loads(raw))
    return cache['json'][key][1]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _stat_key(value):
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def read_stable(source):
    """Reject an in-place rewrite or path replacement during this read."""
    source = Path(source)
    with source.open('rb') as handle:
        before = os.fstat(handle.fileno())
        raw = handle.read()
        after = os.fstat(handle.fileno())
    if _stat_key(before) != _stat_key(after) or _stat_key(after) != _stat_key(source.stat()):
        raise ValueError('source changed during read; retry on next collection')
    return raw


def load_receipt(archive, sha):
    archive = Path(archive)
    if not digest(sha):
        raise ValueError('invalid source digest')
    cache = _CYCLE.get()
    key = (str(archive.resolve()), sha)
    if cache is not None and key in cache['receipts']:
        return cache['receipts'][key]
    receipt = json.loads((archive / 'receipts' / (sha + '.json')).read_text())
    encoding = receipt.get('blob_encoding', 'identity')
    if encoding not in ('identity', 'gzip'):
        raise ValueError('unknown retained source encoding')
    blob = archive / 'blobs' / (sha + ('.gz' if encoding == 'gzip' else ''))
    raw = _read_blob(blob, encoding)
    if (receipt.get('schema_version') != 'exact_boundary_source_receipt_v2'
            or receipt.get('source_sha256') != sha or hashlib.sha256(raw).hexdigest() != sha
            or receipt.get('byte_count') != len(raw)
            or time(receipt.get('first_received_at_utc')) is None
            or time(receipt.get('persisted_at_utc')) is None
            or time(receipt['first_received_at_utc']) > time(receipt['persisted_at_utc'])):
        raise ValueError('retained source receipt or bytes failed verification')
    result = receipt, raw
    if cache is not None:
        cache['receipts'][key] = result
    return result


def _read_blob(path, encoding):
    try:
        if encoding == 'gzip':
            with gzip.open(path, 'rb') as handle:
                raw = handle.read(128*1024*1024+1)
        else:
            raw = path.read_bytes()
    except (gzip.BadGzipFile, EOFError) as exc:
        raise ValueError('compressed source failed verification') from exc
    if len(raw) > 128*1024*1024:
        raise ValueError('retained source exceeds size limit')
    return raw


def capture_file(source, archive):
    """One local capture; no caller-supplied receipt timestamps are accepted.

    The receipt file is the commit marker. An orphan blob after interruption
    is recaptured with a new clock, never assigned an invented earlier receipt.
    Duplicate content keeps its original clock even if the source mtime changes.
    """
    source, archive = Path(source), Path(archive)
    archive.mkdir(parents=True, exist_ok=True)
    with (archive / '.archive.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        raw = read_stable(source)
        if len(raw) > 128*1024*1024:
            raise ValueError('primary source exceeds size limit')
        received = utc_now()
        sha = hashlib.sha256(raw).hexdigest()
        for directory in ('blobs', 'receipts'):
            (archive / directory).mkdir(exist_ok=True)
        receipt_path = archive / 'receipts' / (sha + '.json')
        if receipt_path.exists():
            receipt, _ = load_receipt(archive, sha)
            if time(received) < time(receipt['persisted_at_utc']):
                raise ValueError('local clock moved backward')
            return receipt
        encoding = 'gzip' if len(raw) >= 1024*1024 and not (archive / 'blobs' / sha).exists() else 'identity'
        blob = archive / 'blobs' / (sha + ('.gz' if encoding == 'gzip' else ''))
        if blob.exists():
            if hashlib.sha256(_read_blob(blob, encoding)).hexdigest() != sha:
                raise ValueError('existing source blob corrupted')
        else:
            temporary = blob.with_name('.'+blob.name+'.'+str(uuid4())+'.tmp')
            try:
                encoded = gzip.compress(raw, compresslevel=1, mtime=0) if encoding == 'gzip' else raw
                with temporary.open('xb') as handle:
                    handle.write(encoded); handle.flush(); os.fsync(handle.fileno())
                os.replace(temporary, blob)
            finally:
                temporary.unlink(missing_ok=True)
        directory_fd = os.open(blob.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        persisted = utc_now()
        if time(persisted) < time(received):
            raise ValueError('local clock moved backward')
        receipt = dict(schema_version='exact_boundary_source_receipt_v2', source_sha256=sha,
            source_path=str(source.resolve()), byte_count=len(raw),
            blob_encoding=encoding, stored_byte_count=blob.stat().st_size,
            first_received_at_utc=received, persisted_at_utc=persisted)
        atomic_write(receipt_path, receipt)
        return receipt
