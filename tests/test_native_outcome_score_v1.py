"""Synthetic adversarial tests. These observations are never profit evidence."""
import copy
import gzip
import json
from pathlib import Path
import sqlite3
import time

import pytest

from core.free_market_model_v2 import VARIANTS,fingerprint
from core.native_outcome_score_v1 import ScoreAccumulator,balanced_mean,cache_hints,label_for_case,resolved_event,scores
from work.run_native_outcome_score_v1 import (due_events,encoded,import_cases,initialize,load_cases,
    load_finals,record_response,run,sha)

ROOT=Path(__file__).resolve().parents[1]
P=json.loads((ROOT/'config/native_outcome_score_v1.json').read_bytes())
SLUG='highest-temperature-in-test-on-august-1-2026'
AT='2026-08-02T02:00:00+00:00'


def payload():
    return dict(slug=SLUG,eventDate='2026-08-01',markets=[dict(conditionId='0x'+str(i+1).zfill(64),slug=SLUG+'-'+str(i),
        closed=True,umaResolutionStatus='resolved',closedTime='2026-08-01T23:45:00+00:00',outcomes='["Yes","No"]',
        clobTokenIds=json.dumps([str(100+i*2),str(101+i*2)]),outcomePrices=json.dumps([str(i),str(1-i)])) for i in range(2)])


def response(body=None,received='2026-08-02T01:00:00+00:00'):
    raw=encoded(body or payload());receipt=dict(url='https://gamma-api.polymarket.com/events/slug/'+SLUG,
        request_started_at_utc=received,received_at_utc=received,sha256=sha(raw),http_status=200)
    return dict(status='OK',raw=raw,receipt=receipt)


def finale():
    r=response();return resolved_event(r['raw'],r['receipt'],SLUG,AT,'2026-08-01')


def cases():
    rows=[]
    for i in range(2):
        probs={name:(.2 if i==0 else .8) for name in VARIANTS}
        probs['without_noaa']=.3 if i==0 else .7
        rows.append(dict(id=str(i),case=dict(station='TEST',local_date='2026-08-01',event_slug=SLUG,phase='same_day_06',
            decision_at_utc='2026-08-01T10:00:00+00:00',capture_generation_id='generation',contract_context_sha256='context',
            token_id=str(100+i*2),condition_id='0x'+str(i+1).zfill(64),side='YES',quote={'market_slug':SLUG+'-'+str(i)},
            interval_c=dict(low=None if i==0 else 20.5,high=20.5 if i==0 else None),probabilities=probs,
            baseline_probability=.4 if i==0 else .6,market_mid=.3 if i==0 else .7,decision_influence=False)))
    return rows


def database():
    db=sqlite3.connect(':memory:');initialize(db,'test',P,'synthetic_test',{});return db


def source_db(path):
    db=sqlite3.connect(path)
    db.executescript('CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE cases(id TEXT PRIMARY KEY,day TEXT,decision_at TEXT,token TEXT,input_ids TEXT,body BLOB); CREATE TABLE inputs(sha TEXT PRIMARY KEY,body BLOB);')
    db.executemany('INSERT INTO meta VALUES(?,?)',[('identity',P['source_model_identity']),('epoch','2026-08-01T00:00:00+00:00')])
    raw_plan=encoded(dict(stations=[dict(icao='TEST',tz='UTC')]))
    policy=dict(shadow_only=True,decision_influence=False);raw_policy=encoded(policy)
    ids=dict(aligned='a'*64,direct='b'*64,forecast_pair='c'*64,passport='d'*64,plan=sha(raw_plan),policy=sha(raw_policy))
    for raw in [raw_plan,raw_policy]:db.execute('INSERT INTO inputs VALUES(?,?)',(sha(raw),gzip.compress(raw,mtime=0)))
    for record in cases():
        row=record['case'];key=fingerprint([fingerprint(policy),row['station'],row['local_date'],row['token_id'],row['phase']])
        db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?)',(key,row['local_date'],row['decision_at_utc'],row['token_id'],encoded(ids).decode(),gzip.compress(encoded(row),mtime=0)))
    db.commit();db.close()


def test_receipt_and_condition_bound_outcomes_accept_reversed_outcome_order():
    body=payload()
    for m in body['markets']:
        for key in ['outcomes','clobTokenIds','outcomePrices']:m[key]=json.dumps(list(reversed(json.loads(m[key]))))
    r=response(body);event=resolved_event(r['raw'],r['receipt'],SLUG,AT,'2026-08-01')
    assert event['winning_yes_token']=='102'
    assert event['label_known_by_utc']=='2026-08-02T01:00:00+00:00'
    assert event['first_publication_time_attested'] is False
    assert event['onchain_payout_verified'] is False
    assert label_for_case(cases()[1]['case'],event,AT)==1


@pytest.mark.parametrize('change,error',[
    (lambda x:x.update(slug='wrong'),'gamma_event_slug_mismatch'),
    (lambda x:x.update(eventDate='2026-08-03'),'gamma_event_day_mismatch'),
    (lambda x:x['markets'][0].update(closed=False),'gamma_resolution_pending'),
    (lambda x:x['markets'][0].update(umaResolutionStatus='disputed'),'gamma_resolution_pending'),
    (lambda x:x['markets'][0].update(outcomePrices='[0.5,0.5]'),'gamma_nonbinary_resolved_prices'),
    (lambda x:x['markets'][0].update(outcomePrices='[true,false]'),'boolean_not_number'),
    (lambda x:x['markets'][0].update(outcomePrices='["NaN",1]'),'nonfinite_number'),
    (lambda x:x['markets'][0].update(closedTime='2026-08-03T00:00:00+00:00'),'gamma_market_closed_in_future'),
    (lambda x:x['markets'][0].update(closedTime='2026-08-01T20:00:00'),'timezone_required'),
    (lambda x:x['markets'][1].update(conditionId=x['markets'][0]['conditionId']),'gamma_duplicate_condition'),
    (lambda x:x['markets'][1].update(clobTokenIds=x['markets'][0]['clobTokenIds']),'gamma_duplicate_token'),
    (lambda x:x['markets'][0].update(outcomePrices='[1,0]'),'gamma_event_not_exactly_one_yes_winner'),
    (lambda x:x['markets'][0].update(slug='unrelated-market'),'gamma_market_slug_mismatch'),
])
def test_reject_ambiguous_or_wrong_market_outcomes(change,error):
    body=payload();change(body);r=response(body)
    with pytest.raises((ValueError,KeyError),match=error):resolved_event(r['raw'],r['receipt'],SLUG,AT,'2026-08-01')


@pytest.mark.parametrize('field,value,error',[
    ('sha256','x','gamma_raw_hash_mismatch'),('url','https://example.com','gamma_endpoint_binding'),
    ('http_status',201,'gamma_http_status'),('received_at_utc','2026-08-03T00:00:00+00:00','gamma_receipt_clock'),
    ('request_started_at_utc','2026-08-02T01:01:00+00:00','gamma_receipt_clock')])
def test_receipt_rejection(field,value,error):
    r=response();r['receipt'][field]=value
    with pytest.raises(ValueError,match=error):resolved_event(r['raw'],r['receipt'],SLUG,AT)


@pytest.mark.parametrize('field,value,error',[
    ('condition_id','0x'+'f'*64,'case_condition_side_or_market_mismatch'),
    ('side','NO','case_condition_side_or_market_mismatch'),('token_id','999','case_token_absent_in_outcome'),
    ('local_date','2026-08-02','case_event_day_mismatch'),
    ('decision_at_utc','2026-08-01T23:45:00+00:00','case_after_close_or_label_future'),
    ('decision_influence',True,'case_not_shadow')])
def test_case_binding(field,value,error):
    row=cases()[0]['case'];row[field]=value
    with pytest.raises(ValueError,match=error):label_for_case(row,finale(),AT)


def test_cache_forms_are_only_hints_never_final_labels():
    row=dict(resolution_status='resolved',checked_at_utc='2026-08-02T01:00:00+00:00',closed_time='2026-08-01T23:45:00+00:00',
        token_settlements={'100':0,'101':1,'102':1,'103':0})
    hints,_=cache_hints({SLUG:row},AT);assert hints[SLUG]['grade']=='TOKEN_ONLY_UNVERIFIED'
    row.update(event_slug=SLUG,event_token_ids=['100','101','102','103'],market_token_ids=[dict(market_slug=SLUG+'-'+str(i),token_ids=[str(100+i*2),str(101+i*2)]) for i in range(2)])
    hints,_=cache_hints({SLUG:row},AT);assert hints[SLUG]['grade']=='ROSTER_COMPLETE_UNVERIFIED';assert not hints[SLUG]['final_label_authority']
    with pytest.raises(KeyError):label_for_case(cases()[0]['case'],hints[SLUG],AT)
    row['market_token_ids'][0]['token_ids']=['100','102']
    hints,rejected=cache_hints({SLUG:row},AT);assert not hints and rejected


def test_scores_binary_and_coherent_multiclass_and_ablations():
    result=scores(cases(),{SLUG:finale()},AT,P)
    metrics={m['variant']:m for m in result['binary_metrics'] if m['scope']=='ALL'}
    assert metrics['full']['brier']==pytest.approx(.04)
    assert metrics['without_noaa']['paired_brier']['delta_full']['mean']==pytest.approx(.05)
    assert metrics['full']['paired_brier']['delta_current']['mean']==pytest.approx(-.12)
    multi={m['variant']:m for m in result['multiclass_metrics']}
    assert multi['full']['brier']==pytest.approx(.08)
    assert 'market_mid' not in multi and result['market_mid_multiclass_scored'] is False
    assert result['promotion_allowed'] is False and result['economic_eligible'] is False


def test_equal_event_day_weighting_not_token_volume():
    rows=[dict(station='A',local_date='2026-08-01',event_slug='a',phase='am',loss=0)]*100
    rows+=[dict(station='A',local_date='2026-08-01',event_slug='a',phase='pm',loss=1)]
    rows+=[dict(station='B',local_date='2026-08-01',event_slug='b',phase='am',loss=1)]
    assert balanced_mean(rows,'loss')==.75


def test_compact_aggregation_matches_independent_weighted_means():
    rows=[];acc=ScoreAccumulator()
    for day,n in [('2026-08-01',2),('2026-08-02',9),('2026-08-03',5)]:
        for phase,count in [('am',n),('pm',n*3)]:
            for i in range(count):
                value=(i+1)/30
                row=dict(station='A' if n<8 else 'B',local_date=day,event_slug=day,phase=phase,brier=value,
                    log_loss=value*2,delta_full=-value,delta_current=value if i%3 else None,delta_market=value if phase=='am' else None)
                rows.append(row);acc.add(row)
    for station,phase in [(None,None),('A',None),(None,'am'),('B','pm')]:
        selected=[r for r in rows if (station is None or r['station']==station) and (phase is None or r['phase']==phase)]
        result=acc.summary('test','test',station,phase)
        assert result['brier']==pytest.approx(balanced_mean(selected,'brier'))
        for name in ['delta_full','delta_current','delta_market']:
            expected=balanced_mean(selected,name);actual=result['paired_brier'][name]
            assert actual['cases']==sum(r[name] is not None for r in selected)
            assert actual['mean']==(None if expected is None else pytest.approx(expected))


def test_no_mirrors_no_fake_missing_baseline_and_no_mixed_ladders():
    rows=cases();rows[0]['case']['baseline_probability']=None
    rows[1]['case']['capture_generation_id']='different';rows.append(copy.deepcopy(rows[0]));rows[-1]['id']='NO';rows[-1]['case']['side']='NO'
    result=scores(rows,{SLUG:finale()},AT,P)
    assert result['counters']['scored_yes_cases']==2 and result['counters']['no_mirror_cases_not_scored']==1
    full=next(m for m in result['binary_metrics'] if m['variant']=='full' and m['scope']=='ALL')
    assert full['paired_brier']['delta_current']['cases']==1
    assert not result['multiclass_metrics'] and result['multiclass_rejections']['incomplete_or_mixed_cutoff_ladder']==2


def test_bad_ladder_only_excludes_multiclass_not_valid_binary():
    rows=cases();rows[0]['case']['interval_c']['high']=21
    result=scores(rows,{SLUG:finale()},AT,P)
    assert result['counters']['scored_yes_cases']==2 and not result['multiclass_metrics']
    assert result['multiclass_rejections']['incomplete_interval_partition']==1


def test_market_mid_never_normalized_and_bad_probabilities_not_scored():
    rows=cases();rows[0]['case']['market_mid']=.9;rows[1]['case']['market_mid']=.9
    result=scores(rows,{SLUG:finale()},AT,P)
    metric=next(m for m in result['binary_metrics'] if m['variant']=='market_mid' and m['scope']=='ALL')
    assert metric['brier']==pytest.approx(.41)
    rows[0]['case']['probabilities']['full']=1.01
    result=scores(rows,{SLUG:finale()},AT,P)
    assert result['counters']['score_probability_outside_unit_interval']==1
    assert result['counters']['scored_yes_cases']==1


def test_missing_cutoff_identity_does_not_leave_partial_metrics():
    rows=cases();del rows[0]['case']['capture_generation_id']
    result=scores(rows,{SLUG:finale()},AT,P)
    assert result['counters']['scored_yes_cases']==1
    assert all(m['yes_contract_cases']==1 for m in result['binary_metrics'])


def test_final_replays_and_later_conflict_quarantines_without_rewriting():
    db=database();event={'day':'2026-08-01'}
    assert record_response(db,SLUG,response(),event,AT,P)=='FINAL_REPORTED'
    original=db.execute('SELECT body FROM finals').fetchone()[0]
    assert len(load_finals(db,P,AT))==1
    changed=payload()
    for m in changed['markets']:m['outcomePrices']=json.dumps(list(reversed(json.loads(m['outcomePrices']))))
    record_response(db,SLUG,response(changed),event,AT,P)
    assert not load_finals(db,P,AT)
    assert db.execute('SELECT body FROM finals').fetchone()[0]==original
    assert db.execute('SELECT COUNT(*) FROM fetches').fetchone()[0]==2


def test_reopened_final_is_quarantined_but_transient_http_error_is_not():
    db=database();event={'day':'2026-08-01'};record_response(db,SLUG,response(),event,AT,P)
    record_response(db,SLUG,dict(status='ERROR',error='timeout'),event,AT,P)
    assert len(load_finals(db,P,AT))==1
    body=payload();body['markets'][0]['closed']=False
    record_response(db,SLUG,response(body),event,AT,P)
    assert not load_finals(db,P,AT)


def test_import_preserves_bytes_and_detects_changed_source_case(tmp_path):
    source=tmp_path/'source.sqlite';source_db(source);before=sha(source.read_bytes());db=database()
    result=import_cases(source,db,P,AT,time.monotonic()+10)
    assert result['new_copied_cases']==2 and sha(source.read_bytes())==before
    again=import_cases(source,db,P,AT,time.monotonic()+10);assert again['new_copied_cases']==0
    with sqlite3.connect(source) as src:
        key,blob=src.execute('SELECT id,body FROM cases LIMIT 1').fetchone()
        assert db.execute('SELECT body FROM cases WHERE id=?',(key,)).fetchone()[0]==blob
        row=json.loads(gzip.decompress(blob));row['probabilities']['full']=.55
        src.execute('UPDATE cases SET body=? WHERE id=?',(gzip.compress(encoded(row),mtime=0),key))
    changed=import_cases(source,db,P,AT,time.monotonic()+10)
    assert changed['new_case_conflicts']==1
    assert len(load_cases(db,P)[0])==1
    assert db.execute('SELECT body FROM cases WHERE id=?',(key,)).fetchone()[0]==blob


def test_source_identity_or_plan_drift_rejected(tmp_path):
    source=tmp_path/'source.sqlite';source_db(source)
    with sqlite3.connect(source) as db:db.execute("UPDATE meta SET value='wrong' WHERE key='identity'")
    with pytest.raises(ValueError,match='source_model_identity_changed'):import_cases(source,database(),P,AT,time.monotonic()+10)


def test_stored_case_tampering_is_not_scored(tmp_path):
    source=tmp_path/'source.sqlite';source_db(source);db=database();import_cases(source,db,P,AT,time.monotonic()+10)
    key,blob=db.execute('SELECT id,body FROM cases LIMIT 1').fetchone();body=json.loads(gzip.decompress(blob))
    body['probabilities']['full']=.55
    db.execute('UPDATE cases SET body=? WHERE id=?',(gzip.compress(encoded(body),mtime=0),key))
    with pytest.raises(ValueError,match='stored_case_signature_mismatch'):load_cases(db,P)


def test_nonbinary_revision_revokes_old_final():
    db=database();event={'day':'2026-08-01'};record_response(db,SLUG,response(),event,AT,P)
    body=payload();body['markets'][0]['outcomePrices']='[0.4,0.6]'
    record_response(db,SLUG,response(body),event,AT,P)
    assert not load_finals(db,P,AT)


def test_fetch_queue_maturity_cooldown_and_budget():
    db=database();events={str(i):dict(day='2026-08-01',end_utc='2026-08-02T00:00:00+00:00') for i in range(6)}
    events['future']=dict(day='2026-08-03',end_utc='2026-08-04T00:00:00+00:00')
    due,counts=due_events(db,events,{},P,AT)
    assert len(due)==4 and counts['queued_due_events']==2 and counts['not_yet_local_day_end']==1
    record_response(db,'0',dict(status='ERROR',error='timeout'),events['0'],AT,P)
    due,_=due_events(db,events,{},P,AT);assert '0' not in due and 'future' not in due


def test_final_daily_review_expires_without_unbounded_polling():
    db=database();event=dict(day='2026-08-01',end_utc='2026-08-02T00:00:00+00:00')
    record_response(db,SLUG,response(),event,AT,P)
    assert due_events(db,{SLUG:event},{},P,'2026-08-02T03:00:00+00:00')[0]==[]
    assert due_events(db,{SLUG:event},{},P,'2026-08-03T03:00:00+00:00')[0]==[SLUG]
    due,counts=due_events(db,{SLUG:event},{},P,'2026-08-06T03:00:00+00:00')
    assert due==[] and counts['archived_final_events_not_repolled']==1


def test_end_to_end_offline_final_join_and_idempotent_readonly_import(tmp_path):
    inputs=tmp_path/'input';inputs.mkdir();source=inputs/'native_evidence.sqlite';source_db(source)
    (inputs/'settlements.json').write_text('{}');r=response()
    (inputs/'responses.json').write_bytes(encoded({SLUG:dict(body_utf8=r['raw'].decode(),receipt=r['receipt'])}))
    before=sha(source.read_bytes());out=tmp_path/'out'
    first=run(ROOT,out,inputs,AT);second=run(ROOT,out,inputs,AT)
    assert first['status']==second['status']=='OK'
    assert first['accepted_final_events']==1 and first['scoreboard']['counters']['scored_yes_cases']==2
    assert first['source']['new_copied_cases']==2 and second['source']['new_copied_cases']==0
    assert first['scoreboard']==second['scoreboard'] and sha(source.read_bytes())==before
    assert first['http_requests']==0 and first['evaluation_mode']=='offline_replay'
