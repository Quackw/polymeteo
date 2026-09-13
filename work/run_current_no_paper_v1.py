#!/usr/bin/env python3
"""Isolated SQLite paper accounting; public GET settlement only, never orders."""
import argparse,fcntl,hashlib,json,os,sqlite3,sys,urllib.request,urllib.parse
from pathlib import Path
from datetime import datetime,timezone,timedelta,time
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.current_no_paper_v1 import initial,step,digest,POLICY,clock,settlement
from core.final_bucket_no_shadow_v1 import ZONES

AUTHORIZED_IDENTITY_MIGRATIONS={
    '8d6f6cbe25445ac1539a5700af1b50fc7f8fcb45f90adb7ee826c1b4cf5a81d9':
        'CURRENT_NO_ADMISSION_REPAIR_V2_20260910',
    'f07a3c3af2b5d971f1da5e5cde0edaee157324c2076fc2333bc2aef1bca67616':
        'CURRENT_NO_SOURCE_AUTHORITY_REPAIR_V3_20260910',
    'b3aec90fd5ef6251a9a13b7d8a9e55c6b72ee1d35fccb37cb423b59f50d9b650':
        'CURRENT_NO_SOURCE_LATENCY_RECEIPT_V4_20260910',
    '1d952eee04ef87c531f0a715d1903689f53523da116e8928c7da2b92fd93f19f':
        'CURRENT_NO_ALL_CANDIDATE_LATENCY_V5_20260910',
    '1c304c68137307671978b7002185c73b84e6894c410b9c57fa2f7784a173f9ef':
        'YES_PRIMARY_CURRENT_NO_DIAGNOSTIC_V6_20260910',
}


def load_yes_no_strategy_policy(path):
    """Load the reviewed side hierarchy; fail closed for current-bucket NO."""
    raw=path.read_bytes()
    if len(raw)>100_000:raise ValueError('OVERSIZED_YES_NO_STRATEGY_POLICY')
    policy=json.loads(raw)
    if (policy.get('schema_version')!='yes_no_strategy_policy_v1'
            or policy.get('paper_only') is not True
            or policy.get('live_orders_allowed') is not False
            or (policy.get('primary_lane') or {}).get('side')!='YES'
            or (policy.get('secondary_lane') or {}).get('side')!='NO'
            or (policy.get('secondary_lane') or {}).get('strategy')!='POST_PEAK_UPPER_BUCKET_NO'
            or (policy.get('prohibited_lane') or {}).get('strategy')!='CURRENT_BUCKET_NO'
            or (policy.get('prohibited_lane') or {}).get('new_paper_entries_allowed') is not False):
        raise ValueError('YES_NO_STRATEGY_POLICY_INVALID')
    return policy,hashlib.sha256(raw).hexdigest()


def load_external_open_exposures(root,at):
    """Read the compact current operator owner view; fail closed if it is unavailable."""
    path=root/'outputs/operator_paper_portfolio_v1/latest.json'
    result={'status':'UNAVAILABLE','source_path':str(path),'exposures':[]}
    try:
        report=json.loads(path.read_bytes())
        generated=clock(report.get('generated_at_utc'))
        if not generated or generated>at or (at-generated).total_seconds()>600:
            result['status']='STALE';return result
        exposures=set()
        for level in ('VERIFIED_PAPER','EXPERIMENTAL_PAPER'):
            positions=(((report.get('levels') or {}).get(level) or {}).get('active_positions') or {})
            positions=positions.values() if isinstance(positions,dict) else positions
            for row in positions:
                if not isinstance(row,dict) or row.get('status')!='OPEN':continue
                exposure=row.get('exposure_key')
                if not exposure and row.get('station') and row.get('market_date'):
                    exposure=f"{row['station']}|{row['market_date']}"
                if exposure:exposures.add(str(exposure))
        result.update(status='PROVEN',generated_at_utc=generated.isoformat(),
                      exposures=sorted(exposures),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    except (OSError,ValueError,TypeError,json.JSONDecodeError) as exc:
        result['error_type']=type(exc).__name__
    return result


def load_fast_omo_context(path,at,max_report_age_seconds=180):
    """Load an exact-station OMO view for latency measurement only."""
    result={'status':'UNAVAILABLE','source_path':str(path),'stations':{}}
    try:
        raw=path.read_bytes()
        if len(raw)>2_000_000:raise ValueError('OVERSIZED_OMO_REPORT')
        report=json.loads(raw)
        generated=clock(report.get('generated_at_utc'))
        if (not generated or generated>at or
                (at-generated).total_seconds()>max_report_age_seconds):
            result['status']='STALE';return result
        stations={}
        for city in report.get('cities') or []:
            if not isinstance(city,dict):continue
            station=str(city.get('station') or '').upper()
            row=(city.get('sources') or {}).get('omo') or {}
            observed=clock(row.get('observation_time'))
            received=clock(row.get('first_seen') or row.get('available_at'))
            temp=row.get('temperature_c')
            if (not station or row.get('identity')!='EXACT_STATION_CODE_NOT_SETTLEMENT_AUTHORITY'
                    or not observed or not received or not observed<=received<=generated
                    or not isinstance(temp,(int,float)) or isinstance(temp,bool)):
                continue
            stations[station]=dict(
                source='NOAA_MADIS_OMO',station=station,
                observation_at_utc=observed.isoformat(),
                received_at_utc=received.isoformat(),temperature_c=float(temp),
                report_generated_at_utc=generated.isoformat(),
                identity='EXACT_STATION_CODE_NOT_SETTLEMENT_AUTHORITY',
                decision_influence=False)
        result.update(status='PROVEN' if stations else 'NO_EVIDENCE',stations=stations,
                      generated_at_utc=generated.isoformat(),
                      source_sha256=hashlib.sha256(raw).hexdigest())
    except (OSError,ValueError,TypeError,json.JSONDecodeError) as exc:
        result['error_type']=type(exc).__name__
    return result


def attach_fast_omo_context(snapshot,omo):
    """Attach OMO evidence without changing the weather model input."""
    events=snapshot.get('events') or []
    rows=events.values() if isinstance(events,dict) else events
    for event in rows:
        if not isinstance(event,dict):continue
        station=str(event.get('icao') or '').upper()
        observation=(omo.get('stations') or {}).get(station)
        if observation:
            event.setdefault('weather',{})['fast_operational_observation']=observation
    snapshot['fast_omo_context_status']=omo.get('status')
    snapshot['fast_omo_context_sha256']=omo.get('source_sha256')
    return snapshot


def refresh_final(state,cache,at):
    """At most one public request/run, 30min/event, after local day ends."""
    retries=state.setdefault('settlement_retries',{});receipts=state.setdefault('settlement_receipts',{})
    for event,receipt in receipts.items():
        if cache.get(event,{}).get('resolution_status')!='resolved':cache[event]=receipt
    for p in state['positions'].values():
        if p['status']!='OPEN':continue
        event=p['event_slug'];end=datetime.combine(datetime.fromisoformat(p['day']).date()+timedelta(days=1),time(),ZoneInfo(ZONES[p['station']]))
        if at<end or (clock(retries.get(event)) and (at-clock(retries[event])).total_seconds()<1800):continue
        if settlement(p,cache,at):continue
        retries[event]=at.isoformat()
        try:
            url='https://gamma-api.polymarket.com/events?'+urllib.parse.urlencode({'slug':event})
            req=urllib.request.Request(url,headers={'User-Agent':'PolymeteoPaperReadOnly/1.0'})
            with urllib.request.urlopen(req,timeout=5) as response:raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('OVERSIZED_RESPONSE')
            items=json.loads(raw);e=next(x for x in items if x.get('slug')==event)
            receipt=dict(event_slug=event,checked_at_utc=at.isoformat(),response_sha256=hashlib.sha256(raw).hexdigest(),status='NOT_FINAL')
            markets=e.get('markets') or []
            for m in markets:
                if m.get('conditionId')!=p['condition_id']:continue
                tokens=m.get('clobTokenIds',[]);prices=m.get('outcomePrices',[])
                tokens=json.loads(tokens) if isinstance(tokens,str) else tokens
                prices=json.loads(prices) if isinstance(prices,str) else prices
                if p['token_id'] not in tokens or len(tokens)!=len(prices):continue
                values=list(map(float,prices))
                closed=m.get('closedTime') or e.get('closedTime')
                if m.get('closed') is True and m.get('umaResolutionStatus')=='resolved' and clock(closed) and all(v in (0.,1.) for v in values) and sum(values)==1.:
                    result=dict(event_slug=event,resolution_status='resolved',checked_at_utc=at.isoformat(),closed_time=closed,token_settlements=dict(zip(tokens,values)),source_url=url,response_sha256=receipt['response_sha256'])
                    receipts[event]=result;cache[event]=result;receipt['status']='RESOLVED'
            state['last_settlement_probe']=receipt
        except Exception as exc:state['last_settlement_probe']=dict(event_slug=event,at=at.isoformat(),status='UNAVAILABLE',error_type=type(exc).__name__)
        break



def run(root,output,public_settlement=True):
    output.mkdir(parents=True,exist_ok=True)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        at=datetime.now(timezone.utc)
        raw=(root/'outputs/atomic_probability_passport/latest.json').read_bytes()
        snapshot=json.loads(raw)
        strategy_policy,strategy_policy_sha256=load_yes_no_strategy_policy(
            root/'config/yes_no_strategy_policy_v1.json')
        omo_path=Path(os.environ.get(
            'WEATHER_OMO_SOURCE_EXPERIMENT_LATEST',
            str(root/'outputs/omo_source_experiment_v1/latest.json')))
        omo=load_fast_omo_context(omo_path,at)
        snapshot=attach_fast_omo_context(snapshot,omo)
        scope=json.loads((root/'config/paper_city_scope_v1.json').read_bytes())
        scope['current_bucket_no_new_entries_allowed']=(
            strategy_policy['prohibited_lane']['new_paper_entries_allowed'])
        ownership=load_external_open_exposures(root,at)
        scope['external_open_exposures']=ownership['exposures']
        scope['external_owner_registry_status']=ownership['status']
        cache_path=root/'outputs/pair_market_settlement_cache.json'
        cache=json.loads(cache_path.read_bytes()) if cache_path.exists() else {}
        paths=['core/current_no_paper_v1.py','core/final_bucket_no_shadow_v1.py','work/run_current_no_paper_v1.py']
        identity=digest({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths})
        with sqlite3.connect(output/'paper.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=65536')
            db.executescript('CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY,body TEXT);CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at TEXT);CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY,run_id TEXT,body TEXT);')
            db.execute('BEGIN IMMEDIATE')
            meta=dict(db.execute('SELECT k,v FROM meta'))
            migrated_from=None
            if meta and meta.get('identity')!=identity:
                migrated_from=meta.get('identity')
                if migrated_from not in AUTHORIZED_IDENTITY_MIGRATIONS:
                    raise ValueError('CODE_IDENTITY_CHANGE_REQUIRES_REVIEW')
                db.execute('UPDATE meta SET v=? WHERE k=?',(identity,'identity'))
            if not meta:db.execute('INSERT INTO meta VALUES(?,?)',('identity',identity))
            old=db.execute('SELECT body FROM state WHERE id=1').fetchone()
            state=json.loads(old[0]) if old else initial(at)
            if migrated_from:
                state.setdefault('migrations',[]).append(dict(
                    revision=AUTHORIZED_IDENTITY_MIGRATIONS[migrated_from],
                    migrated_at_utc=at.isoformat(),previous_identity=migrated_from,
                    new_identity=identity,historical_pnl_rewritten=False,
                    existing_positions_rewritten=False))
            if public_settlement:refresh_final(state,cache,at)
            run_id=digest([identity,hashlib.sha256(raw).hexdigest(),digest(cache),at.strftime('%Y-%m-%dT%H:%M')])
            actions=[] if not migrated_from else [dict(action='POLICY_MIGRATION',at=at.isoformat(),
                revision=AUTHORIZED_IDENTITY_MIGRATIONS[migrated_from],previous_identity=migrated_from,
                new_identity=identity,historical_pnl_rewritten=False,existing_positions_rewritten=False)]
            if not db.execute('SELECT 1 FROM runs WHERE id=?',(run_id,)).fetchone():
                state,new_actions=step(state,snapshot,scope,cache,at);actions.extend(new_actions)
                state['fast_omo_context']=dict(
                    status=omo.get('status'),source_path=str(omo_path),
                    generated_at_utc=omo.get('generated_at_utc'),
                    station_count=len(omo.get('stations') or {}),
                    source_sha256=omo.get('source_sha256'),decision_influence=False)
                db.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(json.dumps(state,allow_nan=False),))
                db.execute('INSERT INTO runs VALUES(?,?)',(run_id,at.isoformat()))
                db.executemany('INSERT INTO actions(run_id,body) VALUES(?,?)',[(run_id,json.dumps(a,allow_nan=False)) for a in actions])
            db.commit()
        opened=[p for p in state['positions'].values() if p['status']=='OPEN'];closed=[p for p in state['positions'].values() if p['status']=='CLOSED']
        marks=state.get('last_marks',{});complete=all(marks.get(p['id'],{}).get('status')=='EXECUTABLE_SIMULATION' for p in opened)
        report=dict(schema_version=POLICY['version'],generated_at_utc=at.isoformat(),activation_utc=state['activation_utc'],code_identity=identity,
            policy=POLICY,actual_orders_sent=False,main_portfolio_influence=False,fee_status='SCENARIO_NOT_VERIFIED_MARKET_FEES',
            cash_usd=state['cash_usd'],realized_paper_pnl_usd=state['realized_pnl_usd'],open_positions=opened,closed_positions_count=len(closed),
            open_marks_complete=complete,unrealized_paper_pnl_usd=sum(marks[p['id']]['unrealized_pnl_usd'] for p in opened) if complete else None,
            pending_entries=state['pending'],latest_actions=actions,last_settlement_probe=state.get('last_settlement_probe'),
            external_owner_registry=ownership,policy_migrations=state.get('migrations',[]),
            fast_omo_context=state.get('fast_omo_context'),
            strategy_policy=dict(
                revision=strategy_policy.get('revision'),
                source_sha256=strategy_policy_sha256,
                primary_lane=strategy_policy.get('primary_lane'),
                secondary_lane=strategy_policy.get('secondary_lane'),
                prohibited_lane=strategy_policy.get('prohibited_lane')),
            positions_closed_by_market_exit=sum(p['close_reason']=='REMAINING_EDGE_EXIT' for p in closed),positions_closed_by_settlement=sum(p['close_reason']=='EXACT_TOKEN_SETTLEMENT' for p in closed))
        tmp=output/'latest.tmp';tmp.write_text(json.dumps(report,ensure_ascii=False,allow_nan=False));tmp.replace(output/'latest.json')
        print(json.dumps({k:report[k] for k in ['generated_at_utc','cash_usd','realized_paper_pnl_usd','closed_positions_count']}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);p.add_argument('--no-public-settlement',action='store_true')
    a=p.parse_args();run(a.root,a.output,not a.no_public_settlement)
