from copy import deepcopy
import sqlite3
from work.build_paper_filter_transparency_v1 import build,record

def fixture():
    def row(role,blocks,warnings=()):
        return dict(station='LTAC',local_date='2026-09-12',event_slug=role,role=role,side='YES',token_id=role,
            blocking_reasons=blocks,research_warnings=list(warnings),status='BLOCKED' if blocks else 'ADMITTED_RESEARCH_PAPER')
    return dict(rows=[row('future',['NOT_CURRENT_LOCAL_DAY','BOOK_STALE']),row('weather',['OBSERVATION_UNPROVEN','BOOK_STALE']),row('price',['NET_EDGE_INSUFFICIENT']),row('ok',[],['CALIBRATION_NOT_VALIDATED'])],
        scope_revision='new',evaluated_at_utc='2026-09-12T19:00:00Z',generation_sha256='g',mode='PAPER_RESEARCH_ENABLED',
        actions=[dict(event_slug='ok',side='YES',result='POSITION_CAP')],wallet=dict(cash={'YES':98,'NO':100},positions={
            'old':dict(station='OLD',status='OPEN',cost_usd=1),
            'new':dict(station='NEW',scope_revision='new',status='OPEN',cost_usd=1)}))

def test_exclusions_first_failure_and_warning_not_block():
    x=fixture();before=deepcopy(x);r=build(x);s=r['sides']['YES']
    assert s['current_candidate_rows']==3 and s['excluded_scope_or_date']==1
    assert s['first_failure_counts']['weather_identity']==1 and s['first_failure_counts']['book_execution']==0
    assert s['admitted_rows']==1 and s['wallet_action_counts']=={'POSITION_CAP':1}
    assert [v['event_slug'] for v in r['single_filter_counterfactuals']]==['price']
    assert x==before

def test_old_positions_are_separate_but_capacity_shared():
    r=build(fixture());assert r['cohorts']['current_revision']['open_count']==1
    assert r['cohorts']['prior_revision_or_unversioned']['open_count']==1
    assert r['shared_wallet']['open_count']==2 and not r['shared_wallet']['limit_change_applied']

def test_repeated_generation_deduplicated(tmp_path):
    r=build(fixture());record(r,tmp_path);record(r,tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:assert db.execute('select count(*) from generations').fetchone()[0]==1

def test_shadow_future_requires_exact_token_and_size(tmp_path):
    import gzip,json
    x=fixture();row=x['rows'][2];row.update(condition_id='c',shares=5,entry={'full':True,'net_usd':2.0})
    record(build(x),tmp_path)
    x['generation_sha256']='g2';x['evaluated_at_utc']='2026-09-12T19:05:00Z'
    row['exit_now']={'full':True,'net_usd':3.0,'shares_filled':4}
    record(build(x),tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:case=json.loads(db.execute('select body from watch_cases').fetchone()[0])
    assert case['hypothetical_mark_pnl_usd'] is None
    x['generation_sha256']='g3';x['evaluated_at_utc']='2026-09-12T19:10:00Z';row['exit_now']['shares_filled']=5
    record(build(x),tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:case=json.loads(db.execute('select body from watch_cases').fetchone()[0])
    assert case['hypothetical_mark_pnl_usd']==1.0 and case['hypothetical_pnl_usd'] is None
    x['generation_sha256']='g4';x['evaluated_at_utc']='2026-09-12T19:15:00Z';row['token_id']='different'
    record(build(x),tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:cases=[json.loads(v[0]) for v in db.execute('select body from watch_cases')]
    assert next(c for c in cases if c['token_id']=='price')['hypothetical_mark_pnl_usd'] is None

def test_shadow_final_requires_exact_receipt(tmp_path):
    import json
    x=fixture();row=x['rows'][2];row.update(condition_id='c',shares=5,entry={'full':True,'net_usd':2.0})
    record(build(x),tmp_path)
    x['generation_sha256']='g2';x['evaluated_at_utc']='2026-09-12T20:00:00Z'
    receipt=dict(status='VERIFIED_FINAL',event_slug='price',token_id='other',condition_id='c',response_sha256='sha',token_payout=1,received_at_utc='2026-09-12T19:55:00Z')
    x['wallet']['positions']['settled']=dict(status='CLOSED',cost_usd=2,settlement_receipt=receipt)
    record(build(x),tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:case=json.loads(db.execute('select body from watch_cases').fetchone()[0])
    assert case['hypothetical_pnl_usd'] is None
    receipt['token_id']='price';x['generation_sha256']='g3';x['evaluated_at_utc']='2026-09-12T20:05:00Z'
    record(build(x),tmp_path)
    with sqlite3.connect(tmp_path/'audit.sqlite') as db:case=json.loads(db.execute('select body from watch_cases').fetchone()[0])
    assert case['hypothetical_pnl_usd']==3 and case['outcome_status']=='EXACT_TOKEN_FINAL_OBSERVED'
    assert x['wallet']['cash']=={'YES':98,'NO':100}
