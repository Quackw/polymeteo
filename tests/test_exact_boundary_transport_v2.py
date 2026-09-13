import json
import subprocess
from io import BytesIO

import pytest

from work import exact_boundary_transport_v2 as transport
from work.exact_boundary_source_archive_v2 import load_receipt


def test_download_commits_exact_bytes_and_local_receipt(tmp_path, monkeypatch):
    raw = b'{"schema_version":"atomic_probability_passport_v1", "capture_generation_id":"g1"}'
    def download(args, **kwargs):
        assert args[0] == 'scp' and kwargs['timeout'] == 45
        assert args[-2].endswith('/outputs/atomic_probability_passport/latest.json')
        from pathlib import Path
        Path(args[-1]).write_bytes(raw)
    monkeypatch.setattr(transport.subprocess, 'run', download)
    result = transport.mirror_server_snapshot('atomic', mirror_dir=tmp_path / 'mirror', archive=tmp_path / 'archive')
    receipt, retained = load_receipt(tmp_path / 'archive', result['source_receipt']['source_sha256'])
    assert retained == raw
    assert (tmp_path / 'mirror' / 'atomic.latest.json').read_bytes() == raw
    assert receipt['first_received_at_utc']


@pytest.mark.parametrize('failure', ['timeout', 'schema', 'partial'])
def test_failed_download_preserves_prior_complete_source(tmp_path, monkeypatch, failure):
    mirror = tmp_path / 'mirror'; mirror.mkdir()
    destination = mirror / 'atomic.latest.json'; destination.write_bytes(b'prior snapshot')
    def download(args, **kwargs):
        from pathlib import Path
        Path(args[-1]).write_bytes(b'{}' if failure == 'schema' else b'partial')
        if failure == 'timeout': raise subprocess.TimeoutExpired(args,45)
    monkeypatch.setattr(transport.subprocess, 'run', download)
    with pytest.raises((ValueError, subprocess.TimeoutExpired)):
        transport.mirror_server_snapshot('atomic', mirror_dir=mirror, archive=tmp_path / 'archive')
    assert destination.read_bytes() == b'prior snapshot'
    assert not list(mirror.glob('*.incoming'))


def test_gamma_query_keeps_primary_bytes_and_rejects_wrong_event(tmp_path, monkeypatch):
    raw = json.dumps([{'slug': 'event-day', 'markets': []}]).encode()
    monkeypatch.setattr(transport, 'urlopen', lambda request, timeout: BytesIO(raw))
    result = transport.mirror_gamma_event('event-day', mirror_dir=tmp_path / 'gamma', archive=tmp_path / 'archive')
    assert load_receipt(tmp_path / 'archive', result['source_receipt']['source_sha256'])[1] == raw
    with pytest.raises(ValueError, match='identity invalid'):
        transport.mirror_gamma_event('other-day', mirror_dir=tmp_path / 'gamma', archive=tmp_path / 'archive')
    with pytest.raises(ValueError, match='invalid event slug'):
        transport.mirror_gamma_event('../escape', mirror_dir=tmp_path / 'gamma', archive=tmp_path / 'archive')
