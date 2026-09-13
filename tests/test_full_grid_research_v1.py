from copy import deepcopy
from datetime import datetime, timezone
from core.full_grid_research_v1 import evaluate

AT = datetime(2026, 9, 12, 20, 11, tzinfo=timezone.utc)


def fixture():
    b = dict(token_id='yes', condition_id='c', event_slug='e', side='YES',
             bucket_label='≥26', capture_generation_id='g', fetch_status='ok',
             received_at_utc=AT.isoformat(), order_min_size=5,
             asks_top=[dict(price=.09, size=13.81)], bids_top=[dict(price=.03, size=158)])
    e = dict(icao='MMMX', local_date='2026-09-12', event_slug='e',
             captured_at_utc=AT.isoformat(), capture_generation_id='g', market_ladder=[b])
    d = dict(station='MMMX', local_date='2026-09-12', status='SHADOW_SENSITIVITY_ONLY',
             source_max_c=24, rows=[dict(bucket_label='below', yes_probability=.794,
                                       interval_c=dict(low=None, high=25.5)),
                                    dict(bucket_label='≥26', yes_probability=.206,
                                         interval_c=dict(low=25.5, high=None))])
    return e,d


def test_far_bucket_is_screened_with_dollar_minimum_without_mutating_inputs():
    e,d=fixture();before=deepcopy((e,d));r=evaluate(e,d,at=AT)[0]
    assert r['status']=='RESEARCH_PRICE_CANDIDATE'
    assert r['shares']==11.112
    assert r['entry']['net_usd']>=1
    assert r['net_edge']>=.08
    assert not r['promotion_ready'] and not r['orders_sent'] and not r['financial_positions_created']
    assert (e,d)==before


def test_chart_price_cannot_replace_expensive_ask():
    e,d=fixture();e['market_ladder'][0]['asks_top']=[dict(price=.42,size=20)]
    r=evaluate(e,d,at=AT)[0]
    assert 'NET_EDGE_INSUFFICIENT' in r['blocking_reasons']


def test_no_on_reached_bucket_stays_blocked_even_with_price_edge():
    e,d=fixture();e['market_ladder'][0]['side']='NO';d['source_max_c']=26
    r=evaluate(e,d,at=AT,cooling_confirmed=True)[0]
    assert 'UPPER_BUCKET_NOT_PROVEN_UNREACHED' in r['blocking_reasons']


def test_no_requires_cooling():
    e,d=fixture();e['market_ladder'][0]['side']='NO'
    assert 'PEAK_NOT_CONFIRMED' in evaluate(e,d,at=AT)[0]['blocking_reasons']


def test_stale_book_cannot_be_candidate():
    e,d=fixture();e['market_ladder'][0]['received_at_utc']='2026-09-12T20:00:00+00:00'
    assert 'BOOK_STALE' in evaluate(e,d,at=AT)[0]['blocking_reasons']


def test_depth_must_cover_sized_order_not_only_minimum_shares():
    e,d=fixture();e['market_ladder'][0]['asks_top'][0]['size']=5
    assert 'ENTRY_DEPTH_OR_SIZE_INVALID' in evaluate(e,d,at=AT)[0]['blocking_reasons']


def test_duplicate_token_and_wrong_generation_are_blocked():
    e,d=fixture();e['market_ladder']*=2;e['capture_generation_id']='other'
    for r in evaluate(e,d,at=AT):
        assert 'DUPLICATE_TOKEN' in r['blocking_reasons']
        assert 'BOOK_IDENTITY_MISSING' in r['blocking_reasons']


def test_wrong_distribution_day_is_blocked():
    e,d=fixture();d['local_date']='2026-09-11'
    assert 'DISTRIBUTION_IDENTITY_MISMATCH' in evaluate(e,d,at=AT)[0]['blocking_reasons']
