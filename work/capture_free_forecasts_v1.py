#!/usr/bin/env python3
"""Direct free forecasts, isolated shadow output; one existing compute lock owner."""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta, time, timezone
import hashlib
import json
import re
from pathlib import Path
import sys
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.active_station_scope_v1 import PAUSED_STATIONS
from forecast.free_source_fields_v1 import Fetcher, atomic_json, digest, fetch_field, icon_mapping, utc


def summarize(fields, stations, cycle):
    rows = []
    for model in sorted({f['model'] for f in fields}):
        for station in stations:
            curve = sorted([{'valid_at_utc': f['valid_at_utc'], 'temperature_c': f['points'][station['icao']]['temperature_c'], 'received_at_utc': f['received_at_utc']} for f in fields if f['model'] == model and station['icao'] in f['points']], key=lambda p:p['valid_at_utc'])
            tz = ZoneInfo(station['tz'])
            dates = sorted({utc(p['valid_at_utc']).astimezone(tz).date() for p in curve})
            for day in dates:
                start = datetime.combine(day, time.min, tz).astimezone(timezone.utc)
                end = datetime.combine(day+timedelta(days=1), time.min, tz).astimezone(timezone.utc)
                expected = set()
                tick = start.replace(minute=0, second=0, microsecond=0)
                if tick < start: tick += timedelta(hours=1)
                while tick < end:
                    expected.add(tick);tick += timedelta(hours=1)
                selected = [p for p in curve if start <= utc(p['valid_at_utc']) < end]
                actual = {utc(p['valid_at_utc']) for p in selected}
                rows.append({'station': station['icao'], 'timezone': station['tz'], 'local_date': day.isoformat(), 'model': model, 'cycle_utc': cycle.isoformat(), 'source_role': 'forecast_sampled_temperature_max', 'sampled_tmax_c': max(p['temperature_c'] for p in selected), 'hourly_day_complete': actual == expected, 'missing_hours': len(expected-actual), 'point_count': len(selected), 'available_at_utc': max(p['received_at_utc'] for p in selected), 'curve': selected})
    return rows


def run(plan, output, cache, cycle, models, max_lead):
    if plan.get('shadow_only') is not True or plan.get('decision_influence') is not False:
        raise ValueError('shadow contract required')
    if cycle.minute or cycle.second or cycle.microsecond or cycle.hour not in {0,6,12,18}:
        raise ValueError('invalid forecast cycle')
    now = datetime.now(timezone.utc)
    if cycle > now or now-cycle > timedelta(hours=24):
        raise ValueError('cycle outside current bounded window')
    stations = [s for s in plan['stations'] if s['icao'] not in PAUSED_STATIONS]
    if len({s['icao'] for s in stations}) != len(stations): raise ValueError('duplicate stations')
    scope_sha = digest(json.dumps(stations, sort_keys=True).encode())
    cache.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(plan); fields=[]; errors=[]; mapping=None
    for model in models:
        try:
            if model == 'icon': mapping=icon_mapping(cycle,stations,fetcher,cache)
            for lead in range(max_lead+1):
                path=cache/(cycle.strftime('%Y%m%d%H')+'_'+scope_sha[:16])/f'{model}_{lead:03d}.json'
                if path.exists():
                    field=json.loads(path.read_text())
                    if field['model']!=model or utc(field['cycle_utc'])!=cycle or utc(field['valid_at_utc'])!=cycle+timedelta(hours=lead): raise ValueError('cached identity mismatch')
                else:
                    field=fetch_field(model,cycle,lead,stations,fetcher,mapping)
                    atomic_json(path,field)
                fields.append(field)
        except Exception as e:
            errors.append({'model':model,'error':type(e).__name__+': '+str(e)})
    rows=summarize(fields,stations,cycle)
    generation=digest(json.dumps({'scope_sha256':scope_sha,'fields':fields},sort_keys=True).encode())
    result={'schema_version':'free_forecast_shadow_v1','generated_at_utc':now.isoformat(),'completed_at_utc':datetime.now(timezone.utc).isoformat(),'generation':generation,'shadow_only':True,'decision_influence':False,'live_trading_allowed':False,'status':'ok' if not errors else 'partial','cycle_utc':cycle.isoformat(),'station_count':len(stations),'scope_sha256':scope_sha,'models':models,'max_lead_hours':max_lead,'field_count':len(fields),'network_requests':fetcher.requests,'download_bytes':fetcher.bytes,'errors':errors,'rows':rows,'source_receipts':[{k:v for k,v in f.items() if k!='points'} for f in fields], 'limits':['sampled_max_is_not_official_daily_max','new_direct_products_not_seamless_equivalence_proven','nearest_cell_not_elevation_corrected']}
    atomic_json(output,result)
    if result['status']=='ok':
        history=output.parent/'history'
        atomic_json(history/(cycle.strftime('%Y%m%d%H')+'_'+scope_sha[:16]+'.json'),result)
        for p in history.glob('*.json'):
            if re.fullmatch(r'\d{10}(_[0-9a-f]{16})?\.json',p.name) and datetime.strptime(p.stem[:10],'%Y%m%d%H').replace(tzinfo=timezone.utc)<now-timedelta(days=30):
                p.unlink()
        cycle_dirs=sorted(p for p in cache.iterdir() if p.is_dir() and re.fullmatch(r'\d{10}_[0-9a-f]{16}',p.name))
        for d in cycle_dirs[:-4]:
            for p in d.iterdir():
                if p.is_file() and re.fullmatch(r'(gfs|icon|icon_eu)_\d{3}\.json',p.name):p.unlink()
            if not any(d.iterdir()):d.rmdir()
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--cache',type=Path,required=True);parser.add_argument('--cycle');parser.add_argument('--models',nargs='+',choices=['gfs','icon','icon_eu']);parser.add_argument('--max-lead',type=int)
    a=parser.parse_args();p=json.loads(a.plan.read_text());lead=p['max_lead_hours'] if a.max_lead is None else a.max_lead
    if not 0<=lead<=min(72,p['max_lead_hours']):raise ValueError('lead budget')
    available=datetime.now(timezone.utc)-timedelta(hours=4)
    cycle=utc(a.cycle) if a.cycle else available.replace(hour=available.hour//6*6,minute=0,second=0,microsecond=0)
    result=run(p,a.output,a.cache,cycle,a.models or p['models'],lead)
    print(json.dumps({k:v for k,v in result.items() if k not in {'rows','source_receipts'}}))
    return 0 if result['status']=='ok' else 2

if __name__=='__main__':raise SystemExit(main())
