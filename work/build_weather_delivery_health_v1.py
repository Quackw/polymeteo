#!/usr/bin/env python3
"""Clock- and identity-aware health, using existing receipts only; no HTTP."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3


def utc(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('timezone_required')
    return d.astimezone(timezone.utc)


def read(path):
    try:
        if path.stat().st_size>16*1048576:raise ValueError('input_size')
        return json.loads(path.read_bytes())
    except (OSError,ValueError):return {}


def city_health(row, v1, v2, now):
    cur=row.get('current') or {};station=row['station'];obs=row.get('observation') or {}
    linked=v2.get('source_run_id')==v1.get('run_id')
    t=dict(observation=cur.get('observed_at_utc'),received=cur.get('received_at_utc'),
           calculated=(v1.get('timing') or {}).get('calculation_completed_at_utc'),
           ready=v2.get('v2_ready_utc') if linked else None)
    flags=[];lags={}
    for key,a,b in [('observation_to_receipt','observation','received'),('receipt_to_calculation','received','calculated'),('receipt_to_v2_ready','received','ready')]:
        try:
            delta=(utc(t[b])-utc(t[a])).total_seconds()
            if delta<0:flags.append('INVALID_CLOCK_ORDER:'+key)
            else:lags[key+'_seconds']=delta
        except (ValueError,TypeError,AttributeError):lags[key+'_seconds']=None
    try:
        age=(now-utc(t['observation'])).total_seconds();lags['observation_age_seconds']=age
        if age<0:flags.append('FUTURE_OBSERVATION')
        if age>5400 or cur.get('fresh') is False:flags.append('OBSERVATION_STALE')
    except (ValueError,TypeError,AttributeError):flags.append('OBSERVATION_MISSING')
    if not linked:flags.append('V2_CONSUMER_BEHIND')
    try:
        if (now-utc(v1['generated_at_utc'])).total_seconds()>600:flags.append('PILOT_NOT_UPDATED')
    except (ValueError,KeyError):flags.append('PILOT_CLOCK_MISSING')
    r=next((r for r in v2.get('rows',[]) if r.get('station')==station),{}) if linked else {}
    if linked and r.get('status')!='AVAILABLE':flags.append('MODEL_UNAVAILABLE')
    return dict(station=station,local_date=row['local_date'],source=cur.get('source'),clocks=t,latency=lags,
                current_temperature_c=cur.get('temperature_c'),sampled_high_water_c=obs.get('sampled_high_water_c'),
                official_final_not_inferred=True,source_run_id=v1.get('run_id'),v2_source_run_id=v2.get('source_run_id'),
                context=[dict(source=p.get('source'),station=p.get('station'),role=p.get('role'),settlement_authority=False)
                         for p in row.get('context',[])][-3:],
                status='OK' if not flags else 'ATTENTION',issues=flags,
                ready_means_shadow_calculation_not_order_permission=True)


def request_counts(path,now):
    result={};start=(now-timedelta(hours=24)).isoformat()
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as db:
            earliest=db.execute('SELECT min(at) FROM runs').fetchone()[0]
            for at,text in db.execute('SELECT at,manifest FROM runs WHERE at>=? ORDER BY at',(start,)):
                for name,item in json.loads(text).get('sources',{}).items():
                    rec=item.get('receipt',{});s=result.setdefault(name,dict(attempts=0,errors=0,last_error_at=None,last_success_at=None,http_statuses={}))
                    s['attempts']+=1;code=rec.get('http_status');k=str(code)
                    s['http_statuses'][k]=s['http_statuses'].get(k,0)+1
                    if item.get('error') or code!=200:s['errors']+=1;s['last_error_at']=rec.get('received_at_utc',at)
                    else:s['last_success_at']=rec.get('received_at_utc',at)
        return dict(scope='five_city_pilot_requests_only',requested_since=start,retained_since=earliest,
                    full_24h_retained=bool(earliest and utc(earliest)<=utc(start)),streams=result,
                    other_collectors_24h_errors=None)
    except (OSError,sqlite3.Error,ValueError):return dict(status='UNAVAILABLE',other_collectors_24h_errors=None)


def run(root,out):
    now=datetime.now(timezone.utc);o=root/'outputs'
    v1=read(o/'five_city_observation_pilot_v1/latest.json');v2=read(o/'five_city_pilot_v2/latest.json').get('last',{})
    cities=[city_health(r,v1,v2,now) for r in v1.get('rows',[])]
    delivery=read(o/'new_tech_ensemble_shadow_v1/noaa_hgefs/delivery_receipt.json')
    path=o/'new_tech_ensemble_shadow_v1/noaa_hgefs/latest.json';raw=path.read_bytes() if path.exists() and path.stat().st_size<=16*1048576 else b''
    sha=hashlib.sha256(raw).hexdigest();ensemble=read(o/'new_tech_ensemble_shadow_v1/latest.json')
    consumed={c.get('source_snapshot_id') for c in ensemble.get('cards',[]) if c.get('source_snapshot_id')}
    delivered=delivery.get('status') in ['published','unchanged'] and sha==delivery.get('sha256')
    used=delivery.get('snapshot_id') in consumed
    pair=read(o/'free_forecast_pair_v1/latest.json');direct=read(o/'free_forecast_shadow_v1/latest.json')
    forecast=dict(pair_cycle=pair.get('cycle_utc'),direct_cycle=direct.get('cycle_utc'),pair_id=pair.get('pair_id'),
                  status='PAIR_BEHIND_DIRECT' if direct.get('cycle_utc')!=pair.get('cycle_utc') else 'SAME_CYCLE',
                  publication_failure_details_not_available_on_receiver=True)
    us=read(o/'us_official_source_snapshot.json')
    report=dict(schema_version='weather_delivery_health_v1',generated_at_utc=now.isoformat(),cities=cities,
                noaa_ensemble=dict(status='DELIVERED_AND_CONSUMED' if delivered and used else 'CONSUMER_BEHIND' if delivered else 'DELIVERY_UNPROVEN',
                                   delivery=delivery,receiver_sha256=sha,consumer_snapshot_ids=sorted(consumed),producer_completeness_separate=True),
                forecast=forecast,requests=request_counts(o/'five_city_observation_pilot_v1/journal.sqlite',now),
                synoptic=dict(status='PAUSED_NO_TOKEN' if us.get('errors',{}).get('synoptic')=='missing_token' else 'CHECK_SOURCE_STATUS',
                              last_snapshot_at=us.get('generated_at_utc')),
                decision_influence=False,orders_sent=False,telegram_sent=False)
    out.mkdir(parents=True,exist_ok=True);tmp=out/'latest.tmp';tmp.write_text(json.dumps(report,indent=2,sort_keys=True));tmp.replace(out/'latest.json')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    r=run(a.root,a.output);print(json.dumps(dict(generated_at_utc=r['generated_at_utc'],cities={c['station']:c['status'] for c in r['cities']},noaa=r['noaa_ensemble']['status'],forecast=r['forecast'])))
