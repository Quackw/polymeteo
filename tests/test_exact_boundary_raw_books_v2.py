from copy import deepcopy
import json

import pytest

from test_exact_boundary_atomic_adapter_v2 import passports, adapt
from work.exact_boundary_raw_books_v2 import normalize_raw_books


def raw_books(books):
    source = books['events'][0]
    rows = []
    for q in source['market_ladder']:
        row = deepcopy(q)
        row.update(icao=source['icao'], local_date=source['local_date'],
            book_asset_id=q['token_id'], book_market=q['condition_id'], event_source_contract_match_status='EXACT_MATCH',
            order_min_size='5', weather_facts=dict(market_source_contract_v10=dict(
                date_aligned=True, market_station=source['icao'], settlement_station=source['icao'],
                market_reference_max_c=source['probability_surface']['conditioning_floor_c'],
                wu_intraday_settlement_station_observation=source['weather']['wu_intraday_settlement_station_observation'])))
        rows.append(row)
    return dict(schema_version='temperature_ladder_books_latest_v2', capture_generation_id=books['capture_generation_id'], rows=rows)


def test_raw_later_book_uses_original_forecast_without_new_passport():
    f, b = passports(); raw = raw_books(b)
    result = adapt(f, raw)
    assert result['status'] == 'READY_FOR_ENTRY_EVALUATION'
    assert result['event']['candidate']['quote']['order_min_size'] == 5
    assert result['event']['probability_receipt']['capture_generation_id'] == 'forecast-g1'


@pytest.mark.parametrize('damage', ['generation', 'floor', 'asset', 'condition', 'source_contract', 'proof'])
def test_raw_identity_or_weather_change_is_rejected(damage):
    f, b = passports(); raw = raw_books(b)
    row = raw['rows'][1]
    if damage == 'generation': row['capture_generation_id'] = 'other'
    if damage == 'floor': row['weather_facts']['market_source_contract_v10']['market_reference_max_c'] = 23
    if damage == 'asset': row['book_asset_id'] = 'other'
    if damage == 'condition': row['book_market'] = 'other'
    if damage == 'source_contract': row['event_source_contract_match_status'] = 'UNPROVEN'
    if damage == 'proof':
        row['weather_facts']['market_source_contract_v10']['wu_intraday_settlement_station_observation'] = {}
    assert adapt(f, raw)['event'] is None


def test_collector_can_use_changed_raw_book_with_unchanged_forecast(tmp_path, monkeypatch):
    from test_exact_boundary_collector_v2 import setup
    from work import collect_exact_boundary_v2 as collector
    clock, args, books = setup(tmp_path, monkeypatch)
    raw_path = tmp_path / 'books.json'
    _, initial = passports(); initial['events'][0]['market_ladder'][1]['captured_at_utc'] = '2026-09-07T11:59:50Z'
    raw_path.write_text(json.dumps(raw_books(initial)))
    collector.collect_once(**args, book_source=raw_path, activate=True)
    clock[0] = '2026-09-07T12:00:30Z'
    raw_path.write_text(json.dumps(raw_books(books)))
    result = collector.collect_once(**args, book_source=raw_path)
    assert result['lanes']['HOLD']['entries'] == 1
