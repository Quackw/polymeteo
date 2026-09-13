#!/usr/bin/env python3
"""Same-cycle, same station coordinates and UTC 6h samples for five free models."""
import argparse
from datetime import datetime, timedelta, time, timezone
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from forecast.free_source_fields_v1 import Fetcher, atomic_json, digest, fetch_field, utc
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_forecast_pair_v1 import pack, unpack

MODELS = ('ifs','aifs','gfs','icon','icon_eu')


def publication_pending(errors):
    """Both public locations must have returned only HTTP 404."""
    prefix = 'ValueError: ECMWF and public mirror unavailable: '
    return bool(errors) and all(
        e.get('model') in {'ifs', 'aifs'}
        and e.get('error', '').startswith(prefix)
        and len(e['error'][len(prefix):].split('; ')) == 2
        and all(part.startswith('HTTPError: HTTP Error 404: ')
                for part in e['error'][len(prefix):].split('; '))
        for e in errors)


def summarize_aligned(fields, stations, cycle):
    rows=[]
    for model in MODELS:
        for station in stations:
            points=sorted([dict(valid_at_utc=f['valid_at_utc'],temperature_c=f['points'][station['icao']]['temperature_c'],received_at_utc=f['received_at_utc']) for f in fields if f['model']==model and station['icao'] in f['points']],key=lambda p:p['valid_at_utc'])
            zone=ZoneInfo(station['tz'])
            for day in sorted({utc(p['valid_at_utc']).astimezone(zone).date() for p in points}):
                start=datetime.combine(day,time.min,zone).astimezone(timezone.utc)
                end=datetime.combine(day+timedelta(days=1),time.min,zone).astimezone(timezone.utc)
                tick=start.replace(hour=start.hour//6*6,minute=0,second=0,microsecond=0)
                if tick<start:tick+=timedelta(hours=6)
                expected=set()
                while tick<end:expected.add(tick);tick+=timedelta(hours=6)
                selected=[p for p in points if start<=utc(p['valid_at_utc'])<end]
                actual={utc(p['valid_at_utc']) for p in selected}
                rows.append(dict(station=station['icao'],timezone=station['tz'],local_date=day.isoformat(),model=model,cycle_utc=cycle.isoformat(),source_role='aligned_6h_sampled_max',comparison_cohort='aligned_6h_v1',sampled_tmax_c=max(p['temperature_c'] for p in selected),sampling_day_complete=actual==expected and len(actual)==len(selected),expected_samples=len(expected),point_count=len(selected),sample_times_utc=[p['valid_at_utc'] for p in selected],available_at_utc=max(p['received_at_utc'] for p in selected),curve=selected))
    return rows


def run(plan, base_path, base_cache, output, cache):
    if plan.get('shadow_only') is not True or plan.get('decision_influence') is not False:raise ValueError('shadow plan required')
    stations=[s for s in plan['stations'] if s['icao'] not in PAUSED_STATIONS]
    scope=digest(json.dumps(stations,sort_keys=True).encode());base_raw=base_path.read_bytes();base=json.loads(base_raw)
    if base.get('scope_sha256')!=scope or base.get('status')!='ok' or base.get('decision_influence') is not False:raise ValueError('base scope/status mismatch')
    cycle=utc(base['cycle_utc']);now=datetime.now(timezone.utc);lead=base['max_lead_hours']
    if not 48<=lead<=72 or lead%6 or cycle>now or now-cycle>timedelta(hours=24):raise ValueError('base horizon/cycle invalid')
    cache.mkdir(parents=True,exist_ok=True);fields=[]
    receipts={(f['model'],f['valid_at_utc']):f for f in base['source_receipts']}
    for model in ('gfs','icon','icon_eu'):
        for h in range(0,lead+1,6):
            f=json.loads((base_cache/(cycle.strftime('%Y%m%d%H')+'_'+scope[:16])/f'{model}_{h:03d}.json').read_text())
            if {k:v for k,v in f.items() if k!='points'}!=receipts.get((model,(cycle+timedelta(hours=h)).isoformat())):raise ValueError('base cached field/receipt mismatch')
            fields.append(f)
    limits=dict(plan,max_requests=80,max_download_bytes=100000000,max_wall_seconds=600)
    fetcher=Fetcher(limits);errors=[]
    for model in ('ifs','aifs'):
        try:
            for h in range(0,lead+1,6):
                p=cache/(cycle.strftime('%Y%m%d%H')+'_'+scope[:16])/f'{model}_{h:03d}.json'
                if p.exists():
                    f=json.loads(p.read_text())
                    if f['model']!=model or utc(f['cycle_utc'])!=cycle or utc(f['valid_at_utc'])!=cycle+timedelta(hours=h):raise ValueError('ECMWF cache identity mismatch')
                else:f=fetch_field(model,cycle,h,stations,fetcher);atomic_json(p,f)
                fields.append(f)
        except Exception as e:errors.append(dict(model=model,error=type(e).__name__+': '+str(e)))
    result=dict(schema_version='free_forecast_aligned_v1',status='partial' if errors else 'ok',shadow_only=True,decision_influence=False,live_trading_allowed=False,cycle_utc=cycle.isoformat(),completed_at_utc=datetime.now(timezone.utc).isoformat(),scope_sha256=scope,base_payload_sha256=digest(base_raw),sampling_hours=6,max_lead_hours=lead,models=list(MODELS),field_count=len(fields),rows=summarize_aligned(fields,stations,cycle),generation=digest(json.dumps(fields,sort_keys=True).encode()),download_bytes=fetcher.bytes,network_requests=fetcher.requests,errors=errors,source_receipts=[{k:v for k,v in f.items() if k!='points'} for f in fields],limits=['six_hour_sampled_max_is_not_true_daily_max','native_model_grids_differ_same_requested_station_coordinates','no_elevation_correction','no_settlement_permission','raw_hourly_forecasts_preserved'])
    # Partial attempts are diagnostics, never the current successful product.
    atomic_json(output.parent/'attempt.json',result)
    if not errors:
        atomic_json(output,result)
        pair_path=output.parent.parent/'free_forecast_pair_v1/latest.json'
        atomic_json(pair_path,pack(base_raw,output.read_bytes()))
        history=output.parent/'history';atomic_json(history/(cycle.strftime('%Y%m%d%H')+'_'+scope[:16]+'.json'),result)
        for p in history.glob('*.json'):
            if re.fullmatch(r'\d{10}_[0-9a-f]{16}\.json',p.name) and datetime.strptime(p.stem[:10],'%Y%m%d%H').replace(tzinfo=timezone.utc)<now-timedelta(days=30):p.unlink()
        dirs=sorted(p for p in cache.iterdir() if p.is_dir() and re.fullmatch(r'\d{10}_[0-9a-f]{16}',p.name))
        for d in dirs[:-4]:
            for p in d.iterdir():
                if p.is_file() and re.fullmatch(r'(ifs|aifs)_\d{3}\.json',p.name):p.unlink()
            if not any(d.iterdir()):d.rmdir()
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--base-path',type=Path);a=p.parse_args();root=a.root
    base_path=a.base_path or root/'outputs/free_forecast_shadow_v1/latest.json'
    pair_path=root/'outputs/free_forecast_pair_v1/latest.json'
    if pair_path.exists():
        try:
            inputs,envelope=unpack(pair_path.read_bytes())
            if inputs['direct']==base_path.read_bytes():
                print(json.dumps(dict(status='unchanged',pair_id=envelope['pair_id'],cycle_utc=envelope['cycle_utc'])))
                return 0
        except (ValueError,KeyError,TypeError):
            pass
    r=run(json.loads((root/'config/free_forecast_plan_v1.json').read_text()),base_path,root/'outputs/free_forecast_shadow_v1/cache',root/'outputs/free_forecast_aligned_v1/latest.json',root/'outputs/free_forecast_aligned_v1/cache')
    print(json.dumps({k:v for k,v in r.items() if k not in {'rows','source_receipts','generation'}}))
    if r['status']=='ok':return 0
    # Expected not-yet-published files: retain a verified, unexpired full pair,
    # expose the failed attempt and let the bounded hourly retry fetch it later.
    if publication_pending(r['errors']) and pair_path.exists():
        try:
            _,envelope=unpack(pair_path.read_bytes())
            print(json.dumps(dict(status='waiting_for_provider_publication',retained_pair_id=envelope['pair_id'],retained_cycle_utc=envelope['cycle_utc'],attempted_cycle_utc=r['cycle_utc'])))
            return 0
        except (ValueError,KeyError,TypeError):pass
    return 2

if __name__=='__main__':raise SystemExit(main())
