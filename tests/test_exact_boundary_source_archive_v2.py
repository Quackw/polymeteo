import json

import pytest

from work import exact_boundary_source_archive_v2 as archive


def setup(tmp_path, monkeypatch):
    source = tmp_path / 'source.json'; source.write_bytes(b'{"generation": 1}')
    target = tmp_path / 'archive'
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T12:00:00Z')
    return source, target


def test_exact_bytes_and_first_clock_survive_duplicate_and_source_touch(tmp_path, monkeypatch):
    source, target = setup(tmp_path, monkeypatch)
    first = archive.capture_file(source, target)
    source.touch()
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T13:00:00Z')
    assert archive.capture_file(source, target) == first
    receipt, raw = archive.load_receipt(target, first['source_sha256'])
    assert raw == source.read_bytes()
    source.write_bytes(b'{"generation": 2}')
    second = archive.capture_file(source, target)
    assert second['source_sha256'] != first['source_sha256']
    assert second['first_received_at_utc'] == '2026-09-07T13:00:00Z'
    assert archive.load_receipt(target, first['source_sha256'])[0] == receipt


def test_corrupted_blob_fails_closed(tmp_path, monkeypatch):
    source, target = setup(tmp_path, monkeypatch)
    receipt = archive.capture_file(source, target)
    (target / 'blobs' / receipt['source_sha256']).write_bytes(b'changed')
    with pytest.raises(ValueError, match='verification'):
        archive.capture_file(source, target)


def test_interrupted_receipt_commit_does_not_backdate_later_capture(tmp_path, monkeypatch):
    source, target = setup(tmp_path, monkeypatch)
    original = archive.atomic_write
    def fail(*args):
        raise OSError('injected receipt failure')
    monkeypatch.setattr(archive, 'atomic_write', fail)
    with pytest.raises(OSError):
        archive.capture_file(source, target)
    assert not list((target / 'receipts').glob('*.json'))
    monkeypatch.setattr(archive, 'atomic_write', original)
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T13:00:00Z')
    receipt = archive.capture_file(source, target)
    assert receipt['first_received_at_utc'] == '2026-09-07T13:00:00Z'


def test_replaced_source_during_read_is_rejected(tmp_path, monkeypatch):
    source, _ = setup(tmp_path, monkeypatch)
    original = archive.os.fstat
    calls = []
    def swapped(fd):
        result = original(fd); calls.append(fd)
        if len(calls) == 2:
            replacement = tmp_path / 'replacement'; replacement.write_bytes(b'changed')
            replacement.replace(source)
        return result
    monkeypatch.setattr(archive.os, 'fstat', swapped)
    with pytest.raises(ValueError, match='changed during read'):
        archive.read_stable(source)


def test_backward_clock_does_not_change_committed_receipt(tmp_path, monkeypatch):
    source, target = setup(tmp_path, monkeypatch)
    receipt = archive.capture_file(source, target)
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T11:00:00Z')
    with pytest.raises(ValueError, match='clock moved backward'):
        archive.capture_file(source, target)
    assert archive.load_receipt(target, receipt['source_sha256'])[0] == receipt


def test_archived_sources_to_entry_and_official_fallback(tmp_path, monkeypatch):
    from test_exact_boundary_atomic_adapter_v2 import passports
    from test_exact_boundary_calibration_receipt_v2 import RAW
    from work.adapt_exact_boundary_atomic_v2 import adapt_archived_candidate
    from work.exact_boundary_cohort_v2 import initialize, apply_event, report
    source, target = setup(tmp_path, monkeypatch)
    forecast, books = passports()
    source.write_bytes(RAW)
    calibration = archive.capture_file(source, target)
    source.write_text(json.dumps(forecast))
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T12:00:10Z')
    first = archive.capture_file(source, target)
    source.write_text(json.dumps(books))
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T12:00:30Z')
    second = archive.capture_file(source, target)
    result = adapt_archived_candidate(target, forecast_sha256=first['source_sha256'],
        book_sha256=second['source_sha256'], calibration_sha256=calibration['source_sha256'],
        station='TEST', market_date='2026-09-07')
    assert result['status'] == 'READY_FOR_ENTRY_EVALUATION'
    state = initialize(cohort_id='archive-integration', activated_at_utc='2026-09-07T12:00:00Z')
    state = apply_event(state, result['event'], now_utc='2026-09-07T12:00:31Z')
    assert len(state['positions']) == 1
    settlement = dict(event_id='official', kind='settlement', opportunity_id='TEST|2026-09-07',
        station='TEST', local_date='2026-09-07', token_id='next', source_sha256='a'*64,
        received_at_utc='2026-09-08T12:00:00Z', closed_at_utc='2026-09-08T11:00:00Z', status='RESOLVED', payout=0)
    state = apply_event(state, settlement, now_utc='2026-09-08T12:00:01Z')
    summary = report(state)
    assert summary['independent_official_closed_station_days'] == 1
    assert all(l['known_pnl_usd'] < 0 for l in summary['lanes'].values())
    assert state['events'][0]['evidence']['source_receipts']['forecast'] == first


def test_large_primary_is_losslessly_compressed_with_original_receipt(tmp_path, monkeypatch):
    source, target = setup(tmp_path, monkeypatch)
    raw = b'{"repeated weather evidence": 42}\n'*50000
    source.write_bytes(raw)
    receipt = archive.capture_file(source, target)
    assert receipt['blob_encoding'] == 'gzip'
    assert receipt['stored_byte_count'] < len(raw)/10
    assert archive.load_receipt(target, receipt['source_sha256'])[1] == raw
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T13:00:00Z')
    assert archive.capture_file(source, target) == receipt
    (target / 'blobs' / (receipt['source_sha256']+'.gz')).write_bytes(b'broken gzip')
    with pytest.raises(ValueError, match='verification'):
        archive.load_receipt(target, receipt['source_sha256'])
