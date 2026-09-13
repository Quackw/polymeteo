"""Read-only audit of one paper generation. Never changes admissions or wallet."""
import argparse
from collections import Counter
import hashlib
import json
import gzip
import sqlite3
from pathlib import Path

SCOPE = {'OUTSIDE_ACTIVE_SCOPE','NOT_CURRENT_LOCAL_DAY'}
STAGES = [
 ('weather_identity', {'INVALID_SCOPE','STALE_EVENT','UPSTREAM_SOURCE_GATE','SOURCE_AUTHORITY_UNPROVEN','SOURCE_CONTRACT_STALE','OBSERVATION_UNPROVEN'}),
 ('model_direction', {'UNSUPPORTED_LANE','FINAL_DISTRIBUTION_INVALID','UPPER_BUCKET_NOT_PROVEN_UNREACHED','PEAK_NOT_CONFIRMED'}),
 ('book_execution', {'BOOK_IDENTITY_MISSING','BOOK_STALE','BUCKET_IDENTITY_MISMATCH','ENTRY_DEPTH_OR_SIZE_INVALID'}),
 ('price_edge', {'NET_EDGE_INSUFFICIENT'}),
]
KNOWN = SCOPE | set().union(*(reasons for _, reasons in STAGES))
ADMITTED = {'ADMITTED','ADMITTED_RESEARCH_PAPER'}

def build(report):
    rows=report['rows']; revision=report['scope_revision']; wallet=report['wallet']
    result=dict(schema_version='paper_filter_transparency_v1',evaluated_at_utc=report['evaluated_at_utc'],
        generation_sha256=report['generation_sha256'],scope_revision=revision,
        source_report_sha256=hashlib.sha256(json.dumps(report,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        mode=report['mode'],orders_sent=False,runtime_mutated=False,
        count_unit='candidate rows per generation; wallet actions separately',sides={},cohorts={},
        candidate_audit=[],single_filter_counterfactuals=[],wallet_actions=report.get('actions',[]),outcome_status='NOT_EVALUATED')
    for side in ('YES','NO'):
        selected=[r for r in rows if r['side']==side]
        eligible=[r for r in selected if not set(r['blocking_reasons']) & SCOPE]
        alive=eligible[:];stages=[];first=Counter();warnings=Counter()
        for row in eligible:
            warnings.update(set(row.get('research_warnings',[])))
        for name,reasons in STAGES:
            rejected=[r for r in alive if set(r['blocking_reasons']) & reasons]
            first[name]=len(rejected);alive=[r for r in alive if not set(r['blocking_reasons']) & reasons]
            stages.append(dict(stage=name,remaining=len(alive),rejected_here=len(rejected)))
        unknown=[r for r in alive if set(r['blocking_reasons'])-KNOWN]
        first['unclassified']=len(unknown)
        actual=[r for r in eligible if r['status'] in ADMITTED and not r['blocking_reasons']]
        result['sides'][side]=dict(total_rows=len(selected),excluded_scope_or_date=len(selected)-len(eligible),
            current_candidate_rows=len(eligible),stages=stages,first_failure_counts=dict(first),
            admitted_rows=len(actual),warnings=dict(warnings),
            wallet_action_counts=dict(Counter(a['result'] for a in report.get('actions',[]) if a['side']==side)))
        for r in eligible:
            blocks=set(r['blocking_reasons'])
            if len(blocks)==1:
                result['single_filter_counterfactuals'].append(dict(station=r['station'],event_slug=r['event_slug'],
                    role=r['role'],side=side,token_id=r.get('token_id'),condition_id=r.get('condition_id'),
                    entry=r.get('entry'),shares=r.get('shares'),removed_filter=next(iter(blocks)),
                    actual_admitted=False,would_pass_other_reported_admission_checks=True,
                    wallet_and_execution_not_proven=True,outcome_status='PENDING_EVIDENCE',
                    evidence_generation=report['generation_sha256']))
    for row in rows:
        blocks=set(row['blocking_reasons'])
        first=('outside_scope_or_date' if blocks & SCOPE else
            next((name for name,reasons in STAGES if blocks & reasons),
                 'unclassified' if blocks else 'admitted'))
        result['candidate_audit'].append({**{k:row.get(k) for k in
            ('station','event_slug','local_date','role','side','token_id','condition_id','status','blocking_reasons','research_warnings','entry','exit_now','probability','shares')},
            'first_failed_stage':first,'evidence_generation':report['generation_sha256']})
    for group in ('current_revision','prior_revision_or_unversioned'):
        positions=[p for p in wallet['positions'].values() if
            (p.get('scope_revision')==revision)==(group=='current_revision')]
        opened=[p for p in positions if p['status']=='OPEN'];closed=[p for p in positions if p['status']=='CLOSED']
        result['cohorts'][group]=dict(open_count=len(opened),closed_count=len(closed),
            open_cost_usd=round(sum(p['cost_usd'] for p in opened),6),
            realized_pnl_usd=round(sum(p.get('realized_pnl',0) for p in closed),6),
            open_stations=[p.get('station') for p in opened],
            positions=[{k:p.get(k) for k in ('event_slug','station','side','scope_revision','opened_at_utc','status','cost_usd','realized_pnl','mark_pnl','mark_status','token_id','condition_id','settlement_receipt')} for p in positions])
    result['shared_wallet']=dict(cash=wallet['cash'],open_count=sum(p['status']=='OPEN' for p in wallet['positions'].values()),
        capacity_blocked_actions=[a for a in report.get('actions',[]) if a['result']=='POSITION_CAP'],
        separate_cohort_budgets=False,limit_change_applied=False)
    return result

def markdown(r):
    out=['# Воронка бумажных входов', '',f"Срез UTC: {r['evaluated_at_utc']}. Генерация: `{r['generation_sha256']}`.",
        '', 'Считаются кандидаты одного расчёта. Действия кошелька считаются отдельно; предупреждения не являются запретами.',
        '', '| Этап | YES | NO |','|---|---:|---:|']
    for key,label in [('total_rows','Все строки'),('excluded_scope_or_date','Исключены дата/состав'),('current_candidate_rows','Кандидаты текущего дня')]:
        out.append(f"| {label} | {r['sides']['YES'][key]} | {r['sides']['NO'][key]} |")
    for i,(name,_) in enumerate(STAGES):out.append(f"| Прошли {name} | {r['sides']['YES']['stages'][i]['remaining']} | {r['sides']['NO']['stages'][i]['remaining']} |")
    out.append(f"| Фактически допущены | {r['sides']['YES']['admitted_rows']} | {r['sides']['NO']['admitted_rows']} |")
    out+=['','## Кошелёк','']
    for group,g in r['cohorts'].items():out.append(f"- {group}: открыто {g['open_count']}, вложено ${g['open_cost_usd']:.4f}; закрыто {g['closed_count']}, реализовано ${g['realized_pnl_usd']:.4f}.")
    out+=['','Общий бюджет и лимит пока не разделены; настройки не изменены.','']
    for a in r['wallet_actions']:out.append(f"- {a['side']} {a['event_slug']}: {a['result']}.")
    out+=['','## Теневые кандидаты','',f"Только один сообщённый фильтр мешает {len(r['single_filter_counterfactuals'])} кандидатам. Это список для проверки, а не доказанные пропущенные прибыльные сделки. Стакан, разрешение кошелька и последующий результат ещё требуют проверки."]
    return '\n'.join(out)+'\n'

def record(report, output):
    """Bounded diagnostic journal, isolated from the trading wallet."""
    output.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(output/'audit.sqlite',timeout=2) as db:
        db.execute('CREATE TABLE IF NOT EXISTS generations (id TEXT PRIMARY KEY, at TEXT NOT NULL, body BLOB NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS watch_cases (id TEXT PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL)')
        for candidate in report['single_filter_counterfactuals']:
            if not candidate.get('token_id'): continue
            key=hashlib.sha256(json.dumps([candidate['event_slug'],candidate['side'],candidate['token_id'],candidate['removed_filter']]).encode()).hexdigest()
            case=dict(candidate,first_seen_at=report['evaluated_at_utc'],case_id=key)
            entry=case.get('entry') or {}
            case['original_execution_proven']=(entry.get('full') is True and
                case['removed_filter'] not in STAGES[2][1] and isinstance(entry.get('net_usd'),(int,float)) and
                isinstance(case.get('shares'),(int,float)) and case['shares']>0)
            case['hypothetical_pnl_usd']=None
            db.execute('INSERT OR IGNORE INTO watch_cases VALUES (?,?,?)',(key,report['evaluated_at_utc'],json.dumps(case)))
        followups=[]
        positions=[p for g in report['cohorts'].values() for p in g['positions']]
        # Future quotes/final receipts are evaluated only when exact event,
        # token and size evidence is present. A new favourite is not a match.
        for key,body in db.execute('SELECT id,body FROM watch_cases').fetchall():
            case=json.loads(body)
            if case['first_seen_at']>=report['evaluated_at_utc']:continue
            matches=[r for r in report['candidate_audit'] if r['event_slug']==case['event_slug'] and
                r.get('token_id')==case['token_id'] and r.get('condition_id')==case.get('condition_id') and r['side']==case['side']]
            if matches:
                case['last_seen_at']=report['evaluated_at_utc']
                case['later_admission_statuses']=sorted(set(r['status'] for r in matches))
                case['last_evidence_generation']=report['generation_sha256']
                case['outcome_status']='LATER_DECISION_OBSERVED_RESULT_PENDING'
            case['hypothetical_mark_pnl_usd']=None
            for row in matches:
                quote=row.get('exit_now') or {}
                execution_errors=set(row['blocking_reasons']) & {'BOOK_STALE','BOOK_IDENTITY_MISSING','BUCKET_IDENTITY_MISMATCH','STALE_EVENT'}
                if (case['original_execution_proven'] and not execution_errors and quote.get('full') is True
                    and quote.get('shares_filled')==case.get('shares') and isinstance(quote.get('net_usd'),(float,int))):
                    case['hypothetical_mark_pnl_usd']=round(quote['net_usd']-case['entry']['net_usd'],6)
                    case['mark_evidence_generation']=report['generation_sha256']
                    case['outcome_status']='EXACT_SIZE_EXIT_SCENARIO_NOT_REALIZED'
                    break
            for position in positions:
                receipt=position.get('settlement_receipt') or {}
                if (position.get('status')=='CLOSED' and receipt.get('status')=='VERIFIED_FINAL' and
                    all(receipt.get(k)==case.get(k) for k in ('event_slug','token_id','condition_id')) and
                    receipt.get('response_sha256') and not isinstance(receipt.get('token_payout'),bool) and receipt.get('token_payout') in (0,1) and
                    receipt.get('received_at_utc','')>case['first_seen_at']):
                    case['outcome_status']='EXACT_TOKEN_FINAL_OBSERVED'
                    case['settlement_evidence']=receipt
                    if case['original_execution_proven']:
                        case['hypothetical_pnl_usd']=round(case['shares']*receipt['token_payout']-case['entry']['net_usd'],6)
                    break
            db.execute('UPDATE watch_cases SET body=? WHERE id=?',(json.dumps(case),key))
            followups.append(case)
        db.execute('DELETE FROM watch_cases WHERE id IN (SELECT id FROM watch_cases ORDER BY at DESC,id DESC LIMIT -1 OFFSET 2000)')
        report['shadow_watch_cases']=[json.loads(r[0]) for r in db.execute('SELECT body FROM watch_cases ORDER BY at DESC,id DESC LIMIT 50')]
        report['shadow_followup']=dict(cases=db.execute('SELECT count(*) FROM watch_cases').fetchone()[0],
            later_decisions_observed=sum(c.get('last_seen_at')==report['evaluated_at_utc'] for c in followups),
            monetary_simulation_enabled=False,
            exact_final_observed=sum(c.get("outcome_status")=="EXACT_TOKEN_FINAL_OBSERVED" for c in followups),
            note='Hypothetical alternatives are never aggregated with wallet PnL; missing exact size or final receipt remains unproven.')

        db.execute('INSERT OR IGNORE INTO generations VALUES (?,?,?)',
            (report['generation_sha256'],report['evaluated_at_utc'],gzip.compress(json.dumps(report).encode())))
        # 10,000 five-minute generations ~= 34 days. Raw trading evidence stays
        # in the original executor archive; this journal never owns that archive.
        db.execute('DELETE FROM generations WHERE id IN (SELECT id FROM generations ORDER BY at DESC,id DESC LIMIT -1 OFFSET 10000)')
    for name,body in [('report.json',json.dumps(report,ensure_ascii=False,indent=2)+'\n'),('REPORT.md',markdown(report))]:
        temporary=output/(name+'.tmp');temporary.write_text(body);temporary.replace(output/name)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    result=build(json.loads(args.input.read_text()));args.output.mkdir(parents=True,exist_ok=True)
    record(result,args.output)
