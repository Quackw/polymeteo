import json

import pytest

from test_exact_boundary_atomic_adapter_v2 import passports
from test_exact_boundary_calibration_receipt_v2 import RAW
from work import collect_exact_boundary_v2 as collector
from work import exact_boundary_source_archive_v2 as archive


def setup(tmp_path, monkeypatch):
    clock = ['2026-09-07T12:00:10Z']
    monkeypatch.setattr(collector, 'utc_now', lambda: clock[0])
    monkeypatch.setattr(archive, 'utc_now', lambda: clock[0])
    atomic = tmp_path / 'atomic.json'
    f, b = passports(); atomic.write_text(json.dumps(f))
    calibration = tmp_path / 'calibration'; calibration.mkdir()
    (calibration / 'TEST_forecast_error_memory.csv').write_bytes(RAW)
    gamma = tmp_path / 'gamma'; gamma.mkdir()
    args = dict(atomic_source=atomic, calibration_dir=calibration, gamma_dir=gamma, output_dir=tmp_path / 'cohort')
    return clock, args, b


def test_local_collector_persists_entry_and_primary_official_loss(tmp_path, monkeypatch):
    clock, args, books = setup(tmp_path, monkeypatch)
    first = collector.collect_once(**args, activate=True)
    assert first['lanes']['HOLD']['entries'] == 0
    clock[0] = '2026-09-07T12:00:30Z'
    args['atomic_source'].write_text(json.dumps(books))
    second = collector.collect_once(**args)
    assert second['lanes']['HOLD']['entries'] == 1
    assert second['cohort_id'] == first['cohort_id']
    position_file = args['output_dir'] / 'state.json'
    state = json.loads(position_file.read_text())
    assert len(state['positions']) == 1
    collector.collect_once(**args)
    assert len(json.loads(position_file.read_text())['positions']) == 1
    market = dict(slug='test-day-next', conditionId='condition-next', closed=True, umaResolutionStatus='resolved',
        clobTokenIds=['next', 'no-next'], outcomes=['Yes', 'No'], outcomePrices=['0', '1'],
        closedTime='2026-09-08T08:00:00Z')
    (args['gamma_dir'] / 'test-day.json').write_text(json.dumps([dict(slug='test-day', markets=[market])]))
    clock[0] = '2026-09-08T08:00:10Z'
    final = collector.collect_once(**args)
    assert final['independent_official_closed_station_days'] == 1
    assert all(l['accounted'] == 1 and l['known_pnl_usd'] < 0 for l in final['lanes'].values())
    assert final['profit_proven'] is False


def test_stale_source_cannot_activate_and_reinitialization_preserves_state(tmp_path, monkeypatch):
    clock, args, _ = setup(tmp_path, monkeypatch)
    clock[0] = '2026-09-07T14:00:00Z'
    with pytest.raises(ValueError, match='fresh atomic'):
        collector.collect_once(**args, activate=True)
    assert not (args['output_dir'] / 'state.json').exists()
    # Use a fresh distinct primary file, with no backdated receipt reuse.
    clock[0] = '2026-09-07T14:00:10Z'
    p = json.loads(args['atomic_source'].read_text()); p['generated_at_utc'] = '2026-09-07T14:00:00Z'
    args['atomic_source'].write_text(json.dumps(p))
    collector.collect_once(**args, activate=True)
    before = (args['output_dir'] / 'state.json').read_bytes()
    with pytest.raises(ValueError, match='replace existing cohort'):
        collector.collect_once(**args, activate=True)
    assert (args['output_dir'] / 'state.json').read_bytes() == before
