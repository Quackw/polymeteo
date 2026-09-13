"""Read-only transport of existing server snapshots and public official responses."""
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from work.exact_boundary_source_archive_v2 import capture_file
from work.run_exact_boundary_cohort_v2 import atomic_write

SERVER_SOURCES = {
    'atomic': ('/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json', 'atomic_probability_passport_v1'),
    'books': ('/opt/weather-hunt/new-chat/outputs/temperature_ladder_books/latest.json', 'temperature_ladder_books_latest_v2'),
}


def _publish(incoming, destination, archive, origin):
    receipt = capture_file(incoming, archive)
    os.replace(incoming, destination)
    directory_fd = os.open(destination.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    result = dict(status='RETAINED', origin=origin, destination=str(destination.resolve()), source_receipt=receipt)
    atomic_write(destination.with_suffix('.receipt.json'), result)
    return result


def mirror_server_snapshot(kind, *, mirror_dir, archive):
    remote_path, schema = SERVER_SOURCES[kind]
    directory = Path(mirror_dir); directory.mkdir(parents=True, exist_ok=True)
    destination = directory / (kind+'.latest.json')
    incoming = directory / ('.'+kind+'.'+str(uuid4())+'.incoming')
    origin = 'root@68.183.9.4:'+remote_path
    try:
        subprocess.run(['scp', '-q', '-C', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
                        origin, str(incoming)], check=True, timeout=45, capture_output=True)
        if incoming.stat().st_size > 128*1024*1024:
            raise ValueError('snapshot exceeds bounded transport size')
        payload = json.loads(incoming.read_bytes())
        if payload.get('schema_version') != schema or not payload.get('capture_generation_id'):
            raise ValueError('server source schema or generation invalid')
        return _publish(incoming, destination, archive, origin)
    finally:
        incoming.unlink(missing_ok=True)


def mirror_gamma_event(slug, *, mirror_dir, archive):
    if not isinstance(slug, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+', slug):
        raise ValueError('invalid event slug')
    directory = Path(mirror_dir); directory.mkdir(parents=True, exist_ok=True)
    destination = directory / (slug+'.json')
    incoming = directory / ('.'+slug+'.'+str(uuid4())+'.incoming')
    origin = 'https://gamma-api.polymarket.com/events?'+urlencode({'slug': slug})
    try:
        with urlopen(Request(origin, headers={'User-Agent': 'polymeteo-exact-boundary-paper-v2'}), timeout=30) as response:
            raw = response.read(8*1024*1024+1)
        if len(raw) > 8*1024*1024:
            raise ValueError('official response exceeds bounded transport size')
        payload = json.loads(raw)
        if (not isinstance(payload, list) or len(payload) != 1
                or not isinstance(payload[0], dict) or payload[0].get('slug') != slug):
            raise ValueError('official response event identity invalid')
        incoming.write_bytes(raw)
        return _publish(incoming, destination, archive, origin)
    finally:
        incoming.unlink(missing_ok=True)
