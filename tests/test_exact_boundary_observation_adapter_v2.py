import json

import pytest

from test_exact_boundary_cohort_v2 import entered, settle
from work import exact_boundary_source_archive_v2 as archive
from work.exact_boundary_observation_adapter_v2 import adapt_reached, adapt_exit_book
from work.exact_boundary_cohort_v2 import apply_event


def fixture(tmp_path, monkeypatch, damage=None, fahrenheit=False):
    state, _ = entered()
    position = state['positions']['SAEZ|2026-09-07']
    position['entry'].update(event_slug='event-day', market_slug='market11', condition_id='condition11')
    row = dict(schema_version='wu_intraday_normalized_observation_v1', station='SAEZ', observation_id='SAEZ',
        local_date='2026-09-07', timezone='America/Argentina/Buenos_Aires', query_role='settlement',
        observed_at_utc='2026-09-07T14:59:00Z', source_payload_sha256='b'*64,
        native_unit='F' if fahrenheit else 'C', temp_native=51.8 if fahrenheit else 11)
    evidence = dict(status='PROVEN', settlement_source_identity_status='PROVEN', payload_quality_status='PROVEN',
        collector_code_identity_status='PROVEN', capture_generation_id='g2', station='SAEZ', local_date='2026-09-07',
        query_role='settlement', settlement_query_matches_registry=True, expected_observation_id='SAEZ',
        native_unit=row['native_unit'], timezone=row['timezone'], normalized_observations=[row])
    quote = dict(token_id='yes11', side='YES', event_slug='event-day', market_slug='market11', condition_id='condition11',
        capture_generation_id='g2', bucket_interval_c=dict(low=10.5, high=11.5), present=True, fetch_status='ok',
        captured_at_utc='2026-09-07T15:00:00Z', book_hash='exit', order_min_size=5, bids_top=[dict(price=.5, size=100)])
    source = dict(icao='SAEZ', local_date='2026-09-07', event_slug='event-day', capture_generation_id='g2',
        weather=dict(market_station='SAEZ', settlement_station='SAEZ', wu_intraday_settlement_station_observation=evidence),
        market_ladder=[quote])
    payload = dict(schema_version='atomic_probability_passport_v1', capture_generation_id='g2', events=[source])
    if damage == 'authority': evidence['status'] = 'NO_EVIDENCE'
    if damage == 'wrong_station': row['observation_id'] = 'OTHER'
    if damage == 'wrong_local_day': row['observed_at_utc'] = '2026-09-08T05:00:00Z'
    if damage == 'pre_entry': row['observed_at_utc'] = '2026-09-07T14:00:00Z'
    if damage == 'unit': row['native_unit'] = 'K'
    if damage == 'below': row['temp_native'] = 10
    if damage == 'generation': source['capture_generation_id'] = 'wrong'
    if damage == 'foreign_condition': quote['condition_id'] = 'other'
    if damage == 'fetch_failed': quote['fetch_status'] = 'error'
    if damage == 'missing_token': quote['token_id'] = 'other'
    if damage == 'depth': quote['bids_top'][0]['size'] = 1
    path = tmp_path / 'atomic.json'; path.write_text(json.dumps(payload))
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T15:00:10Z')
    store = tmp_path / 'archive'; receipt = archive.capture_file(path, store)
    return state, store, receipt['source_sha256'], payload, path


@pytest.mark.parametrize('fahrenheit', [False, True])
def test_proven_observation_then_later_book_can_close_tp(tmp_path, monkeypatch, fahrenheit):
    state, store, sha, payload, path = fixture(tmp_path, monkeypatch, fahrenheit=fahrenheit)
    key = 'SAEZ|2026-09-07'
    reached = adapt_reached(store, sha, opportunity_id=key, position=state['positions'][key])
    assert reached['status'] == 'REACHED_EVENT_READY'
    state = apply_event(state, reached['event'], now_utc='2026-09-07T15:00:11Z')
    # Same snapshot's book predates receipt of the reaching fact: cannot exit.
    book = adapt_exit_book(store, sha, opportunity_id=key, position=state['positions'][key])
    state = apply_event(state, book['event'], now_utc='2026-09-07T15:00:12Z')
    assert state['positions'][key]['lanes']['TP25']['status'] == 'OPEN'
    payload['events'][0]['market_ladder'][0]['captured_at_utc'] = '2026-09-07T15:00:20Z'
    path.write_text(json.dumps(payload))
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-07T15:00:25Z')
    receipt = archive.capture_file(path, store)
    book = adapt_exit_book(store, receipt['source_sha256'], opportunity_id=key, position=state['positions'][key])
    state = apply_event(state, book['event'], now_utc='2026-09-07T15:00:26Z')
    state = settle(state)
    assert state['positions'][key]['lanes']['HOLD']['pnl_usd'] < 0
    assert state['positions'][key]['lanes']['TP25']['pnl_usd'] > 0


@pytest.mark.parametrize('damage', ['authority', 'wrong_station', 'wrong_local_day', 'pre_entry', 'unit', 'below', 'generation'])
def test_unproven_observation_does_not_trigger(tmp_path, monkeypatch, damage):
    state, store, sha, _, _ = fixture(tmp_path, monkeypatch, damage)
    result = adapt_reached(store, sha, opportunity_id='SAEZ|2026-09-07', position=state['positions']['SAEZ|2026-09-07'])
    assert result['event'] is None


@pytest.mark.parametrize('damage', ['foreign_condition', 'fetch_failed', 'missing_token', 'generation'])
def test_unproven_book_is_rejected(tmp_path, monkeypatch, damage):
    state, store, sha, _, _ = fixture(tmp_path, monkeypatch, damage)
    result = adapt_exit_book(store, sha, opportunity_id='SAEZ|2026-09-07', position=state['positions']['SAEZ|2026-09-07'])
    assert result['event'] is None
