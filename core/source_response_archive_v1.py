"""Content-addressed evidence, separate from settlement authority."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timezone


def _retain(root, body, *, source, station, day, representation):
    """No request URLs, headers or credentials accepted. Receipt is local wall time."""
    root = Path(root)
    digest = hashlib.sha256(body).hexdigest()
    directory = root / 'payloads' / digest[:2]
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + '.bin')
    # Exclusive creation; immutable payloads are never replaced.
    try:
        with target.open('xb') as handle:
            handle.write(body)
    except FileExistsError:
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('archive_payload_integrity_failed')
    receipt = dict(source=source, station=station, day=day,
                   received_at=datetime.now(timezone.utc).isoformat(),
                   sha256=digest, representation=representation,
                   payload_path=str(target.relative_to(root)),
                   settlement_authorized=False)
    encoded = (json.dumps(receipt, sort_keys=True) + '\n').encode()
    fd = os.open(root / 'receipts.jsonl', os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, encoded)
    finally:
        os.close(fd)
    return receipt


def retain(root, body, *, source, station, day, representation, max_bytes=256*1024*1024):
    """Fail visibly at quota; never delete evidence or block weather on caller side."""
    if len(body) > 8*1024*1024:
        raise ValueError("archive_response_too_large")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        counter = root / '.reserved_bytes'
        used = int(counter.read_text()) if counter.exists() else sum(
            p.stat().st_size for p in root.rglob('*') if p.is_file())
        digest = hashlib.sha256(body).hexdigest()
        target = root / 'payloads' / digest[:2] / (digest + '.bin')
        reserve = (0 if target.exists() else len(body)) + 4096
        if used + reserve > max_bytes:
            raise ValueError('archive_quota_reached')
        temporary = root / '.reserved_bytes.tmp'
        temporary.write_text(str(used + reserve))
        os.replace(temporary, counter)
        return _retain(root, body, source=source, station=station, day=day,
                       representation=representation)
