import json
from pathlib import Path

from test_exact_boundary_atomic_adapter_v2 import passports
from test_exact_boundary_raw_books_v2 import raw_books
from work import refresh_exact_boundary_v2 as runner
from work import collect_exact_boundary_v2 as collector
from work import exact_boundary_source_archive_v2 as archive


def test_transport_to_local_activation_and_stale_resume(tmp_path, monkeypatch):
    clock = ['2026-09-07T12:00:10Z']
    for module in (runner, collector, archive):
        monkeypatch.setattr(module, 'utc_now', lambda: clock[0])
    f, b = passports()
    def mirror(kind, *, mirror_dir, archive):
        path = Path(mirror_dir); path.mkdir(parents=True, exist_ok=True)
        payload = f if kind == 'atomic' else raw_books(b)
        target = path / (kind+'.latest.json'); target.write_text(json.dumps(payload))
        return dict(status='RETAINED', source_receipt={'source_sha256': 'a'*64})
    monkeypatch.setattr(runner, 'mirror_server_snapshot', mirror)
    out = tmp_path / 'cohort'
    first = runner.refresh_once(out, initialize=True)
    assert first['status'] == 'COLLECTED' and first['entries'] == 0
    clock[0] = '2026-09-07T14:00:00Z'
    def unavailable(*args, **kwargs):
        raise TimeoutError('source unavailable')
    monkeypatch.setattr(runner, 'mirror_server_snapshot', unavailable)
    second = runner.refresh_once(out)
    assert second['status'] == 'COLLECTED' and second['entries'] == 0
    assert len(second['errors']) == 2
    assert second['cohort_id'] == first['cohort_id']


def test_failed_first_fetch_cannot_create_cohort(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError('source unavailable')
    monkeypatch.setattr(runner, 'mirror_server_snapshot', unavailable)
    result = runner.refresh_once(tmp_path, initialize=True)
    assert result['status'] == 'WAITING_FOR_COMPLETE_INITIAL_SOURCES'
    assert not (tmp_path / 'state.json').exists()
