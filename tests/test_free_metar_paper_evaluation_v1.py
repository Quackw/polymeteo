"""Synthetic economic-accounting tests, not evidence of market profitability."""
from copy import deepcopy
import gzip
import json
import sqlite3

import pytest

from core.free_metar_paper_evaluation_v1 import aggregate, scoreboard
from work.evaluate_free_metar_paper_v1 import evaluate
from work.run_free_metar_paper_v1 import encoded, run, sha, signature
from work.run_native_outcome_score_v1 import record_response
from test_free_metar_paper_v1 import fixture, public, ROOT, AT

FINAL_AT = '2026-09-09T01:00:00+00:00'


def prepare(tmp_path, missing_native=False, empty_token=None):
    root,data,out,row,view,gamma,p = fixture(tmp_path)
    (root/'config/free_metar_paper_v1.json').write_bytes((ROOT/'config/free_metar_paper_v1.json').read_bytes())
    if missing_native:
        for c in row['prediction']['contracts']:c['native_full_probability']=None
        with sqlite3.connect(data/'source.sqlite') as db:
            index=db.execute('SELECT input_ids FROM cases').fetchone()[0]
            blob=gzip.compress(encoded(row),mtime=0)
            db.execute('UPDATE cases SET body=?,source_signature=?',(blob,signature(row['id'],row['local_date'],row['cutoff_utc'],index,blob)))
    if empty_token:
        responses=json.loads((data/'responses.json').read_bytes());item=responses['book:'+empty_token]
        body=json.loads(item['body_utf8']);body['asks']=[]
        responses['book:'+empty_token]=public('book',empty_token,body,item['receipt']['received_at_utc'])
        (data/'responses.json').write_bytes(encoded(responses))
    result=run(root,out,input_dir=data,as_of=AT)
    assert result['status']=='OK'
    return data,out,row,view,gamma,p


def source_final(data,row,view,gamma,p,at=FINAL_AT,winner=1):
    for i,m in enumerate(gamma['markets']):
        m.update(closed=True,umaResolutionStatus='resolved',closedTime='2026-09-08T22:00:00+00:00',outcomePrices=[int(i==winner),int(i!=winner)])
    response=public('event',view['event_slug'],gamma,at)
    with sqlite3.connect(data/'source.sqlite') as db:
        record_response(db,view['event_slug'],dict(status='OK',raw=response['body_utf8'].encode(),receipt=response['receipt']),
            dict(day=row['local_date']),at,json.loads((ROOT/'config/free_metar_outcome_score_v1.json').read_bytes()))
    (data/'source_latest.json').write_bytes(encoded(dict(status='OK',identity=p['source_score_identity'],generated_at_utc=at)))


def assess(data,out,dest,at=None):
    at=at or json.loads((out/'latest.json').read_bytes())['generated_at_utc']
    return evaluate(out/'evidence.sqlite',out/'latest.json',data/'source.sqlite',data/'source_latest.json',dest,at)


def pair(result, left='decayed_current_bias', right='saved_current_model', strategy='exact_yes'):
    return next(p for p in result['paired_comparisons'] if p['left']==left+'/'+strategy and p['right']==right+'/'+strategy)


def test_open_positions_do_not_turn_into_zero_return_evidence(tmp_path):
    data,out,*_=prepare(tmp_path)
    r=assess(data,out,tmp_path/'assessment')
    assert r['decisions']==12 and r['distinct_contexts']==1
    assert r['assessment_counts']=={'PENDING_OUTCOME':12}
    assert r['integrity_replay']['fills_checked']==18
    assert {s['field'] for s in r['scoped_differences']}=={'station','phase','primary_family'}
    assert all(v['evaluated_pairs']==0 for s in r['scoped_differences'] for c in s['comparisons'] for v in c['views'].values())
    for view in pair(r)['views'].values():
        assert view['evaluated_pairs']==0
        assert view['left']['total_pnl_usd']['lower_fee_scenario_pnl_usd'] is None
    assert not r['profit_verified']


def test_final_is_accounted_when_weather_and_original_paper_report_fail(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path)
    original=(out/'evidence.sqlite').read_bytes()
    (data/'native.json').unlink();(data/'passport.json').unlink()
    source_final(data,row,view,gamma,p)
    failed=json.loads((out/'latest.json').read_bytes())
    for key in ['portfolios','source_state_sha256']:failed.pop(key,None)
    failed['status']='SOURCE_UNAVAILABLE';(out/'latest.json').write_bytes(encoded(failed))
    r=assess(data,out,tmp_path/'assessment',FINAL_AT)
    assert r['assessment_counts']=={'EVALUATED_FINAL':12}
    assert r['evaluated_positions_missing_from_original_ledger']==12
    assert r['absolute_alternatives']['decayed_current_bias/exact_yes']['total_pnl_usd']['lower_fee_scenario_pnl_usd']>0
    assert r['absolute_alternatives']['saved_current_model/exact_yes']['total_pnl_usd']['lower_fee_scenario_pnl_usd']<0
    v=pair(r)['views']['available_comparable_model_decisions']
    assert v['evaluated_pairs']==1 and v['delta_left_minus_right']['total_pnl_usd']['cash_fee_pnl_usd']>0
    assert (out/'evidence.sqlite').read_bytes()==original
    assert not r['original_execution_cash_changed'] and r['network_requests']==0


def test_unavailable_baseline_is_coverage_loss_not_model_comparison(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path,missing_native=True)
    source_final(data,row,view,gamma,p)
    r=assess(data,out,tmp_path/'assessment',FINAL_AT)
    v=pair(r,right='saved_native_full')
    assert v['views']['operational_common_decisions']['evaluated_pairs']==1
    assert v['views']['available_comparable_model_decisions']['eligible_contexts']==0
    baseline=r['absolute_alternatives']['saved_native_full/exact_yes']
    assert baseline['eligibility_counts']=={'MODEL_UNAVAILABLE':1}
    assert baseline['evaluated_filled_decisions']==0 and baseline['total_pnl_usd']['cash_fee_pnl_usd']==0


def test_unfilled_and_partial_basket_losses_remain_in_paired_results(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path,empty_token='101')
    source_final(data,row,view,gamma,p)
    r=assess(data,out,tmp_path/'assessment',FINAL_AT)
    v=pair(r)['views']['available_comparable_model_decisions']
    assert v['evaluated_pairs']==1 and v['left']['evaluated_unfilled_attempts']==1
    assert v['left']['total_pnl_usd']['cash_fee_pnl_usd']==0
    basket=r['absolute_alternatives']['noaa_only/adjacent_basket']
    assert basket['evaluated_partial_baskets']==1
    assert basket['total_pnl_usd']['cash_fee_pnl_usd']==pytest.approx(-.5225)
    assert basket['total_pnl_usd']['share_fee_pnl_usd']==pytest.approx(-.5)


def test_revised_final_removes_evidence_without_overwriting_old_assessment(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path)
    source_final(data,row,view,gamma,p);assess(data,out,tmp_path/'first',FINAL_AT)
    original=(tmp_path/'first/report.json').read_bytes()
    revised='2026-09-09T02:00:00+00:00'
    source_final(data,row,view,gamma,p,at=revised,winner=2)
    r=assess(data,out,tmp_path/'revised',revised)
    assert r['assessment_counts']=={'QUARANTINED':12}
    assert pair(r)['views']['operational_common_decisions']['evaluated_pairs']==0
    assert (tmp_path/'first/report.json').read_bytes()==original


def test_source_forecast_removed_never_relabels_old_decision_as_valid(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path)
    with sqlite3.connect(data/'source.sqlite') as db:db.execute('DELETE FROM cases')
    r=assess(data,out,tmp_path/'assessment')
    assert r['changed_forecasts']==1 and r['assessment_counts']=={'QUARANTINED':12}


def test_modified_fill_with_new_hash_is_rejected_by_frozen_replay(tmp_path):
    data,out,*_=prepare(tmp_path)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        key,body=db.execute('SELECT id,body FROM attempts LIMIT 1').fetchone()
        value=json.loads(gzip.decompress(body));value['fills'][0]['cost_usd']=0.
        raw=encoded(value);db.execute('UPDATE attempts SET body=?,sha=? WHERE id=?',(gzip.compress(raw,mtime=0),sha(raw),key))
    with pytest.raises(ValueError,match='fill_changed'):assess(data,out,tmp_path/'assessment')


def test_database_sidecar_cannot_escape_snapshot_hash(tmp_path):
    data,out,*_=prepare(tmp_path)
    (data/'source.sqlite-wal').write_bytes(b'not part of the main-file hash')
    with pytest.raises(ValueError,match='standalone_database_snapshot'):
        assess(data,out,tmp_path/'assessment')


def test_different_quotes_or_clocks_are_unmatched_and_days_are_not_phases(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path)
    source_final(data,row,view,gamma,p);assess(data,out,tmp_path/'assessment',FINAL_AT)
    rows=json.loads((tmp_path/'assessment/rows.json').read_bytes())
    right=next(r for r in rows if r['cohort']=='saved_current_model/exact_yes')
    right['common_context']='different_quotes'
    r=scoreboard(rows,FINAL_AT);v=pair(r)
    assert v['shared_contexts']==0 and v['left_only']==v['right_only']==1
    x=deepcopy(rows[0]);y=deepcopy(x)
    x['monetary_result']=dict.fromkeys(x['monetary_result'],1.)
    y['monetary_result']=dict.fromkeys(y['monetary_result'],3.)
    y['phase']='later-phase'
    z=deepcopy(x);z['local_date']='2026-09-09';z['event_slug']='next-day'
    totals=aggregate([x,y,z])
    assert totals['evaluated_decisions']==3 and totals['event_days']==2 and totals['dates']==2
    assert totals['mean_event_day_pnl_usd']['cash_fee_pnl_usd']==2.5


def test_valid_abstention_is_paired_but_portfolio_block_is_not_model_skill(tmp_path):
    data,out,row,view,gamma,p=prepare(tmp_path)
    source_final(data,row,view,gamma,p);assess(data,out,tmp_path/'assessment',FINAL_AT)
    rows=json.loads((tmp_path/'assessment/rows.json').read_bytes())
    chosen=next(r for r in rows if r['cohort']=='saved_current_model/exact_yes')
    chosen.update(eligibility='VALID_ABSTENTION',monetary_result=dict.fromkeys(chosen['monetary_result'],0.))
    assert pair(scoreboard(rows,FINAL_AT))['views']['available_comparable_model_decisions']['evaluated_pairs']==1
    chosen['eligibility']='PORTFOLIO_CONSTRAINT'
    v=pair(scoreboard(rows,FINAL_AT))['views']
    assert v['available_comparable_model_decisions']['eligible_contexts']==0
    assert v['operational_common_decisions']['evaluated_pairs']==1
