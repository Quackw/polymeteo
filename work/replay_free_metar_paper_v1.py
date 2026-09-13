#!/usr/bin/env python3
"""Offline replay of frozen decisions, subsequent public books and cashflows."""
import argparse,json,sqlite3,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_market_model_v2 import fingerprint,utc
from core.free_metar_paper_v1 import quote_views,select,settlement
from core.free_paper_strategies_v2 import fill_leg,require
from core.native_outcome_score_v1 import resolved_event
from work.run_free_metar_paper_v1 import CODE,encoded,expand,sha,stored,signature,portfolios,merged,verify_response


def replay(database,latest):
    report=json.loads(latest.read_bytes());at=report['generated_at_utc']
    require('portfolios' in report,'paper_replay_no_portfolios')
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN');meta=dict(db.execute('SELECT key,value FROM meta'))
        p=json.loads(meta['policy']);code=json.loads(meta['code'])
        require(meta['identity']==report['identity']==fingerprint(dict(code=code,policy_sha256=meta['policy_sha256'],mode=meta['mode'])),'paper_replay_identity')
        require(meta['mode']==report['evaluation_mode'] and code==report['code_identity'] and set(code)==set(CODE),'paper_replay_code_roster')
        cache={}
        def raw(digest):
            if digest not in cache:
                saved=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone();require(saved is not None,'paper_replay_input_missing')
                value=expand(saved[0],16000000);require(sha(value)==digest,'paper_replay_input_changed');cache[digest]=value
            return cache[digest]
        for name,digest in code.items():require((ROOT/name).read_bytes()==raw(digest),'paper_replay_frozen_code_changed:'+name)
        require(json.loads(raw(meta['policy_sha256']))==p and meta['policy_sha256']==report['policy_sha256'],'paper_replay_policy')
        forecasts={}
        for key,sig,index,blob in db.execute('SELECT * FROM forecasts'):
            row=json.loads(expand(blob,p['max_case_bytes']))
            require(signature(key,row['local_date'],row['cutoff_utc'],index,blob)==sig,'paper_replay_forecast_changed')
            require(key==row['id'],'paper_replay_forecast_id');forecasts[key]=row
        decisions=stored(db,'decisions');attempts=stored(db,'attempts');closed=stored(db,'closed')
        require(set(attempts)<=set(decisions) and set(closed)<=set(attempts),'paper_replay_orphan_records')
        fills_checked=0
        for key,attempt in attempts.items():
            intent=decisions[key];require(intent['status']=='INTENT_FROZEN','paper_replay_attempt_without_intent')
            require(utc(intent['decision_at_utc'])<=utc(attempt['attempt_completed_at_utc'])<=utc(at),'paper_replay_attempt_clock')
            if attempt.get('reason')=='previous_run_interrupted':
                require(attempt['fills']==[] and attempt['status']=='UNFILLED','paper_replay_interruption_changed');continue
            require(len(attempt['fills'])==len(intent['legs']),'paper_replay_fill_roster')
            for leg,fill in zip(intent['legs'],attempt['fills']):
                if fill.get('reason')=='post_decision_public_read_failed':
                    results=fill['public_read_results'];require(len(results)==2 and any(r['status']!='OK' for r in results),'paper_replay_false_read_failure')
                    for k in ['shares','cost_usd','fee_upper_usd','fee_share_deduction']:require(fill[k]==0.,'paper_replay_failed_read_has_cashflow')
                    require(fill['status']=='UNFILLED' and fill['actual_fill'] is False,'paper_replay_failed_read_status')
                    require((fill['token_id'],fill['condition_id'])==(leg['token_id'],leg['condition_id']),'paper_replay_failed_fill_token')
                else:
                    receipts=fill['receipts'];require(len(receipts)==2,'paper_replay_receipts')
                    responses=[]
                    for kind,ident,receipt in zip(['info','book'],[leg['condition_id'],leg['token_id']],receipts):
                        body=raw(receipt['sha256']);response=dict(status='OK',body=json.loads(body),raw=body,receipt=receipt)
                        verify_response(kind,ident,response);responses.append(response)
                    expected=fill_leg(intent,leg,responses[0]['body'],responses[1]['body'],receipts,p['execution'])
                    require(encoded(expected)==encoded(fill),'paper_replay_fill_changed')
                fills_checked+=1
            count=sum(f['shares']>0 for f in attempt['fills'])
            require(attempt['status']==('UNFILLED' if not count else 'OPEN_PAPER' if count==len(attempt['fills']) else 'PARTIAL_BASKET'),'paper_replay_attempt_status')
        for key,value in closed.items():
            intent=decisions[key];position=dict(intent,**attempts[key]);forecast=forecasts[intent['forecast_case_id']]
            body=raw(value['raw_gamma_sha256']);final=resolved_event(body,value['final_receipt'],intent['event_slug'],at,intent['local_date'])
            expected=settlement(position,forecast,final,json.loads(body),value['label_known_by_utc'])
            require(encoded(expected)==encoded({k:v for k,v in value.items() if k!='accounting_recorded_at_utc'}),'paper_replay_cashflow_changed')
            require(utc(value['label_known_by_utc'])<=utc(value['accounting_recorded_at_utc'])<=utc(at),'paper_replay_closeout_accounting_clock')
        prior=[]
        def earlier_rows(cutoff,state):
            result=[]
            for old in prior:
                r=dict(old);attempt=attempts.get(old['id']);cl=closed.get(old['id'])
                if attempt and utc(attempt['attempt_completed_at_utc'])<=utc(cutoff):r.update(attempt)
                conflict=old['forecast_case_id'] in state['changed'] or old['event_slug'] in state['quarantines']
                if cl and utc(cl['accounting_recorded_at_utc'])<=utc(cutoff):
                    conflict=conflict or state['finals'].get(old['event_slug'])!=cl['outcome_signature']
                    if not conflict:r.update(status='CLOSED_PAPER',closeout=cl)
                if conflict:r['status']='QUARANTINED'
                result.append(r)
            return result
        for key in [key for key, in db.execute('SELECT id FROM decisions ORDER BY rowid')]:
            decision=decisions[key];cutoff=decision['decision_at_utc'];forecast=forecasts[decision['forecast_case_id']]
            require(meta['mode']=='offline_recorded_inputs' or utc(meta['epoch'])<=utc(cutoff),'paper_replay_before_epoch')
            require(utc(cutoff)<=utc(at),'paper_replay_future_decision')
            require(key==fingerprint([meta['identity'],decision['event_slug'],decision['station'],decision['local_date'],decision['model'],decision['strategy'],decision['phase']]),'paper_replay_decision_id')
            ids=decision['snapshot_ids'];native=json.loads(raw(ids['native']));passport_raw=raw(ids['passport'])
            require(sha(passport_raw)==native['input_sha256']['passport'],'paper_replay_quote_snapshot')
            views=quote_views(native,json.loads(passport_raw),p,cutoff)
            view=views[decision['station'],decision['local_date'],decision['event_slug']]
            gamma_raw=raw(decision['gamma_event_sha256']);gamma=json.loads(gamma_raw);receipt=decision['gamma_receipt']
            verify_response('event',decision['event_slug'],dict(status='OK',raw=gamma_raw,body=gamma,receipt=receipt))
            require(0<=(utc(cutoff)-utc(receipt['received_at_utc'])).total_seconds()<=180,'paper_replay_gamma_clock')
            state=json.loads(raw(decision['eligibility_context']['source_state_sha256']));earlier=earlier_rows(cutoff,state)
            balance=portfolios(earlier,p)[decision['cohort']];saved_balance=decision['eligibility_context']['balance']
            for field in ['reserved_usd','paper_cash_available_usd']:
                require(abs(balance[field]-saved_balance[field])<1e-8,'paper_replay_balance_changed:'+field)
            require(balance['entry_frozen']==saved_balance['entry_frozen'],'paper_replay_quarantine_gate')
            open_ids=[r['id'] for r in earlier if r['event_slug']==decision['event_slug'] and r['cohort']==decision['cohort'] and r['status'] in
                {'OPEN_PAPER','PARTIAL_BASKET','INTENT_FROZEN','QUARANTINED'}]
            require(open_ids==decision['eligibility_context']['open_event_position_ids'],'paper_replay_open_position_gate')
            try:
                require(not open_ids,'position_already_open_for_event')
                expected=select(forecast,view,gamma,decision['model'],decision['strategy'],cutoff,p)
                if expected['status']=='INTENT_FROZEN':
                    require(not balance['entry_frozen'],'portfolio_quarantined');reserve=expected['reservation_usd']
                    require(reserve<=balance['paper_cash_available_usd'],'paper_cash_exhausted')
                    require(reserve+balance['reserved_usd']<=p['execution']['paper_max_reserved_usd_per_cohort'],'paper_exposure_cap')
            except (ValueError,KeyError,TypeError) as exc:expected=dict(status='NO_ENTRY',reasons=[str(exc)],legs=[])
            require(all(encoded(decision.get(k))==encoded(v) for k,v in expected.items()),'paper_replay_selection_changed')
            prior.append(decision)
        state=json.loads(raw(report['source_state_sha256']))
        state['finals']={s:{'outcome_signature':sig} for s,sig in state['finals'].items()}
        require(encoded(portfolios(merged(db,state,at),p))==encoded(report['portfolios']),'paper_replay_portfolios_changed')
    return dict(status='PAPER_DECISIONS_BOOKS_AND_CASHFLOWS_REPRODUCED',identity=report['identity'],decisions_checked=len(decisions),
        fills_checked=fills_checked,closed_positions_checked=len(closed),network_requests=0,actual_profit=False,profit_verified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',type=Path,required=True);parser.add_argument('--latest',type=Path,required=True)
    parser.add_argument('--report',type=Path);args=parser.parse_args();result=replay(args.database,args.latest)
    if args.report:args.report.write_bytes(encoded(result)+b'\n')
    print(json.dumps(result,indent=2))
