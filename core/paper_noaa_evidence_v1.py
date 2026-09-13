"""Small content-addressed NOAA receipts; cache loss cannot erase a decision."""
import gzip
import json
from pathlib import Path
from core.noaa_intraday_receipt_v1 import digest


def read_cache(path):
    if path is None:
        return {}
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(8*1024*1024+1)
        if len(raw) > 8*1024*1024:
            return {}
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def retain(output, cache, event_keys, *, directory_name='noaa_source_evidence'):
    if directory_name not in ('noaa_source_evidence','peak_context_evidence'):
        raise ValueError('EVIDENCE_DIRECTORY_INVALID')
    references = {}
    for key in sorted(set(event_keys)):
        entry = cache.get(key)
        receipt = entry.get('receipt') if isinstance(entry, dict) else None
        if not isinstance(receipt, dict):
            continue
        identity = digest(receipt)
        root = Path(output)/directory_name
        root.mkdir(parents=True, exist_ok=True)
        path = root/(identity+'.json.gz')
        if path.exists():
            with gzip.open(path, 'rb') as stream:
                saved = stream.read(4*1024*1024+1)
            if len(saved) > 4*1024*1024 or digest(json.loads(saved)) != identity:
                raise ValueError('SOURCE_EVIDENCE_CORRUPTED')
        else:
            body = json.dumps(receipt,sort_keys=True,allow_nan=False).encode()
            if len(body)>4*1024*1024:
                raise ValueError('SOURCE_EVIDENCE_TOO_LARGE')
            tmp = path.with_suffix('.tmp')
            tmp.write_bytes(gzip.compress(body,mtime=0));tmp.replace(path)
        references[key] = dict(sha256=identity,path=str(path),schema_version=receipt.get('schema_version'))
    return references


def prepare(output, path, event_keys):
    """Optional source failure blocks NOAA NO, not marks or existing positions."""
    try:
        cache = read_cache(path)
        references = retain(output, cache, event_keys)
        return cache, references, 'RETAINED' if references else 'NO_SOURCE_RECEIPTS'
    except (OSError, ValueError, TypeError, EOFError):
        return {}, {}, 'SOURCE_EVIDENCE_UNAVAILABLE'
