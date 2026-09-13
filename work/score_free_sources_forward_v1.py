#!/usr/bin/env python3
"""Prospective source evidence on server68; no fitting, network, or decision writes."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, time, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import sqlite3
import statistics
from zoneinfo import ZoneInfo

MODELS = ('ifs', 'aifs', 'gfs', 'icon', 'icon_eu')
PAUSED = {'ZSJN', 'ZHCC'}

def utc(s):
    d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    if d.tzinfo is None: raise ValueError('timezone required')
    return d.astimezone(timezone.utc)

def finite(x):
    n = float(x)
    if not math.isfinite(n): raise ValueError('nonfinite')
    return n

def sha(raw): return hashlib.sha256(raw).hexdigest()

def atomic(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n')
    tmp.replace(path)

def init(db, now, scope):
    db.executescript('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS forecasts (id TEXT PRIMARY KEY, seen TEXT, day TEXT, body TEXT); CREATE TABLE IF NOT EXISTS truths (id TEXT PRIMARY KEY, seen TEXT, day TEXT, body TEXT);')
    db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('epoch', now.isoformat()))
    db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('scope', scope))
    if db.execute('SELECT value FROM meta WHERE key="scope"').fetchone()[0] != scope:
        raise ValueError('scope changed: use a separate experiment output directory')
    return utc(db.execute('SELECT value FROM meta WHERE key="epoch"').fetchone()[0])

def normalize(row, model, stations, scope, completed=None):
    station = row.get('station', row.get('icao'))
    if station not in stations or station in PAUSED: raise ValueError('station outside scope')
    tz = row.get('timezone', row.get('tz'))
    if tz != stations[station]['tz']: raise ValueError('station timezone mismatch')
    day = datetime.fromisoformat(row['local_date']).date().isoformat()
    aligned = row.get('comparison_cohort') == 'aligned_6h_v1'
    if aligned:
        if row.get('sampling_day_complete') is not True: raise ValueError('partial aligned day')
        samples = row.get('sample_times_utc', [])
        if len(samples) != row.get('expected_samples') or len(set(samples)) != len(samples): raise ValueError('invalid aligned samples')
        start = datetime.combine(datetime.fromisoformat(day).date(), time.min, ZoneInfo(tz)).astimezone(timezone.utc)
        end = datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1), time.min, ZoneInfo(tz)).astimezone(timezone.utc)
        tick = start.replace(hour=start.hour//6*6,minute=0,second=0,microsecond=0)
        expected = set()
        while tick < end:
            if tick >= start: expected.add(tick)
            tick += timedelta(hours=6)
        if {utc(s) for s in samples} != expected: raise ValueError('missing aligned day samples')
        for sample in samples:
            tick = utc(sample)
            if tick.hour % 6 or tick.minute or tick.second or tick.astimezone(ZoneInfo(tz)).date().isoformat() != day: raise ValueError('invalid aligned sample time')
        value = finite(row['sampled_tmax_c']); available = max(utc(row['available_at_utc']), utc(completed))
        coverage = 'common_utc_6h_full'; coordinate_scope = scope
    elif model in {'gfs', 'icon', 'icon_eu'}:
        if row.get('hourly_day_complete') is not True: raise ValueError('partial day')
        value = finite(row['sampled_tmax_c']); available = max(utc(row['available_at_utc']), utc(completed))
        coverage = 'hourly_full'; coordinate_scope = scope
    else:
        if row.get('full_day_coverage') is not True: raise ValueError('partial day')
        value = finite(row['tmax_c']); available = utc(row['generated_at_utc'])
        coverage = 'legacy_declared_full_sampled'; coordinate_scope = 'legacy_plan_not_aligned'
    if row.get('model') != model: raise ValueError('model mismatch')
    cycle = utc(row['cycle_utc'])
    if cycle > available: raise ValueError('future cycle')
    result = dict(station=station, day=day, timezone=tz, model=model, value=value,
                available=available.isoformat(), cycle=cycle.isoformat(), coverage=coverage,
                coordinate_scope=coordinate_scope)
    if aligned:
        result.update(comparison_cohort='aligned_6h_v1',sample_times_utc=samples)
    return result

def ingest(db, root, plan, now, epoch):
    stations = {s['icao']:s for s in plan['stations'] if s['icao'] not in PAUSED}
    scope = sha(json.dumps(plan['stations'], sort_keys=True).encode())
    health = {}; rejected = Counter()
    for group, rel in [('direct','outputs/free_forecast_shadow_v1/latest.json'), ('ifs','outputs/models/ifs_tmax_shadow.jsonl'), ('aifs','outputs/models/aifs_tmax_shadow.jsonl'), ('aligned','outputs/free_forecast_aligned_v1/latest.json')]:
        try:
            p = root/rel
            if p.stat().st_size > 8_000_000: raise ValueError('forecast byte limit')
            raw = p.read_bytes(); completed = None
            if group in {'direct', 'aligned'}:
                payload = json.loads(raw)
                if payload.get('scope_sha256') != scope or payload.get('status') != 'ok' or payload.get('shadow_only') is not True or payload.get('decision_influence') is not False:
                    raise ValueError('direct output contract mismatch')
                rows = payload['rows']; completed = payload['completed_at_utc']
            else: rows = [json.loads(s) for s in raw.splitlines() if s.strip()]
            latest = None; accepted = 0
            for row in rows:
                model = row.get('model') if group in {'direct', 'aligned'} else group
                try:
                    if model not in MODELS: raise ValueError('unknown model')
                    item = normalize(row, model, stations, scope, completed)
                    at = utc(item['available'])
                    if at > now: raise ValueError('future delivery')
                    latest = max(latest, at) if latest else at
                    if item['day'] < epoch.astimezone(ZoneInfo(item['timezone'])).date().isoformat(): continue
                    body = json.dumps(item, sort_keys=True)
                    db.execute('INSERT OR IGNORE INTO forecasts VALUES (?,?,?,?)', (sha(body.encode()), now.isoformat(), item['day'], body))
                    accepted += 1
                except (ValueError, TypeError, KeyError) as e: rejected[str(e)] += 1
            age = (now-latest).total_seconds()/3600 if latest else None
            health[group] = dict(status='ok' if accepted and age is not None and age <= 9 else 'stale_or_empty', age_hours=age, rows=accepted, input_sha256=sha(raw))
        except (OSError, ValueError, KeyError, TypeError) as e: health[group] = dict(status='unavailable', error=type(e).__name__+': '+str(e))
    p = root/'outputs/official_weather_closeouts/latest.json'
    try:
        if p.stat().st_size > 32_000_000: raise ValueError('truth byte limit')
        raw = p.read_bytes(); passports = json.loads(raw)['passports']; accepted = 0
        for row in passports.values():
            try:
                station = row.get('station'); day = row.get('market_date', '')
                if station not in stations or station in PAUSED: continue
                if day < epoch.astimezone(ZoneInfo(stations[station]['tz'])).date().isoformat(): continue
                if row.get('status') != 'PROVEN' or row.get('settlement_source_identity_status') != 'PROVEN': continue
                if not all(row.get(k) is True for k in ('source_finalized','station_aligned','date_aligned')): continue
                if not row.get('source_payload_sha256'): continue
                family = row.get('official_source_family') or row.get('source_kind')
                if not family: continue
                available = utc(row['collected_at_utc'])
                end = datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1), time.min, ZoneInfo(stations[station]['tz'])).astimezone(timezone.utc)
                if end > now or available > now or available < end: continue
                item = dict(station=station, day=day, family=family, actual=finite(row['official_daily_max_c']), source_sha256=row['source_payload_sha256'], available=available.isoformat(), target_role='provider_final_observation_not_market_resolution')
                body = json.dumps(item,sort_keys=True)
                db.execute('INSERT OR IGNORE INTO truths VALUES (?,?,?,?)', (sha(body.encode()),now.isoformat(),day,body));accepted += 1
            except (ValueError, KeyError, TypeError): rejected['invalid_truth'] += 1
        health['truth'] = dict(status='ok' if accepted else 'waiting_for_finalized_truth', accepted=accepted, input_sha256=sha(raw))
    except (OSError,ValueError,KeyError,TypeError) as e: health['truth']=dict(status='unavailable',error=type(e).__name__+': '+str(e))
    return health, dict(rejected)

def score(db, now, epoch):
    selected = {}; pending = Counter()
    for seen, body in db.execute('SELECT seen, body FROM forecasts'):
        r = json.loads(body); available = max(utc(seen), utc(r['available']))
        for hour in (0,6,12):
            cutoff = datetime.combine(datetime.fromisoformat(r['day']).date(),time(hour),ZoneInfo(r['timezone'])).astimezone(timezone.utc)
            if cutoff < epoch or cutoff > now or available > cutoff or cutoff-utc(r['cycle']) > timedelta(hours=48): continue
            key=(r.get('comparison_cohort','operational_exports_v1'),r['station'],r['day'],hour,r['model'])
            if key not in selected or (utc(r['cycle']),available) > selected[key][0]: selected[key]=((utc(r['cycle']),available),r)
    truth = defaultdict(list)
    for seen, body in db.execute('SELECT seen, body FROM truths'):
        r=json.loads(body)
        if utc(seen)<=now and utc(r['available'])<=now:truth[(r['station'],r['day'],r['family'])].append(r)
    valid = {}; conflicts=0
    for k,rs in truth.items():
        if len({r['actual'] for r in rs}) != 1: conflicts+=1;continue
        valid[k]=rs[0]
    rows=[]
    for (cohort,station,day,hour,model),(_,r) in sorted(selected.items()):
        targets=[v for (s,d,f),v in valid.items() if (s,d)==(station,day)]
        if not targets:pending['forecast_cases_without_final_truth']+=1
        for t in targets:rows.append(dict(r, comparison_cohort=cohort, hour=hour, family=t['family'], actual=t['actual'], error_c=r['value']-t['actual'], source_sha256=t['source_sha256']))
    groups=defaultdict(list)
    for r in rows:groups[(r['comparison_cohort'],r['station'],r['hour'],r['family'],r['model'])].append(r['error_c'])
    metrics=[dict(comparison_cohort=c,station=s,hour=h,family=f,model=m,n=len(xs),mae_c=statistics.mean(abs(x) for x in xs),bias_c=statistics.mean(xs)) for (c,s,h,f,m),xs in sorted(groups.items())]
    cases=defaultdict(dict)
    for r in rows:cases[(r['comparison_cohort'],r['station'],r['day'],r['hour'],r['family'])][r['model']]=r
    pairs=defaultdict(list)
    for (cohort,s,d,h,f),models in cases.items():
        if not {'ifs','aifs'}<=models.keys(): continue
        actual=models['ifs']['actual'];base=statistics.mean(models[m]['value'] for m in ('ifs','aifs'))
        for m in ('gfs','icon','icon_eu'):
            if m not in models:continue
            if cohort == 'aligned_6h_v1' and (len({models[k]['cycle'] for k in ('ifs','aifs',m)}) != 1 or len({tuple(models[k]['sample_times_utc']) for k in ('ifs','aifs',m)}) != 1):
                pending['aligned_cycle_or_sample_mismatch'] += 1
                continue
            # Prespecified equal-weight diagnostic addition; not calibrated production blend.
            candidate=(models['ifs']['value']+models['aifs']['value']+models[m]['value'])/3
            delta=abs(candidate-actual)-abs(base-actual)
            for station_group in (s,'ALL'):
                pairs[(cohort,station_group,h,f,m)].append((d,delta))
    comparisons=[]
    for (cohort,s,h,f,m),rs in sorted(pairs.items()):
        days=defaultdict(list)
        for d,x in rs:days[d].append(x)
        ci=None
        if len(days)>=5:
            rng=random.Random(20260907);keys=sorted(days);draws=sorted(statistics.mean(x for k in rng.choices(keys,k=len(keys)) for x in days[k]) for _ in range(500));ci=[draws[12],draws[487]]
        minimum_cases = 100 if s == 'ALL' else 20
        comparisons.append(dict(comparison_cohort=cohort,station=s,hour=h,family=f,added_model=m,n=len(rs),dates=len(days),delta_mae_c=statistics.mean(x for _,x in rs),date_cluster_95pct=ci,review_status='INSUFFICIENT_EVIDENCE' if len(days)<20 or len(rs)<minimum_cases else 'REVIEW_REQUIRED_NO_AUTO_PROMOTION'))
    return dict(selected_forecast_cases=len(selected),scored_cases=len(rows),pending=dict(pending),truth_conflicts_quarantined=conflicts,by_station_cutoff_source=metrics,paired_addition_checks=comparisons)

def run(root, plan_path, output, now):
    output.mkdir(parents=True,exist_ok=True);plan=json.loads(plan_path.read_text())
    scope=sha(json.dumps(plan['stations'],sort_keys=True).encode())
    with sqlite3.connect(output/'evidence.sqlite',timeout=5) as db:
        db.execute('PRAGMA max_page_count=65536')
        epoch=init(db,now,scope);health,rejected=ingest(db,root,plan,now,epoch)
        db.execute('CREATE TABLE IF NOT EXISTS checks (at TEXT PRIMARY KEY, body TEXT)')
        db.execute('INSERT OR IGNORE INTO checks VALUES (?,?)',(now.isoformat(),json.dumps(health,sort_keys=True)))
        # A rolling 60-day experiment. SQLite reuses freed pages; no other output is pruned.
        oldest=(now-timedelta(days=60)).date().isoformat()
        for table in ('forecasts','truths'):db.execute(f'DELETE FROM {table} WHERE day < ?', (oldest,))
        db.execute('DELETE FROM checks WHERE at < ?', (oldest,))
        availability=defaultdict(Counter)
        for (body,) in db.execute('SELECT body FROM checks'):
            for group,value in json.loads(body).items():availability[group][value['status']]+=1
        report=dict(schema_version='free_source_forward_v1',generated_at_utc=now.isoformat(),epoch_utc=epoch.isoformat(),shadow_only=True,decision_influence=False,live_trading_allowed=False,promotion_status='NOT_PROMOTED',health=health,rejected=rejected,**score(db,now,epoch),limits=['first_seen_is_conservative_hourly_collector_time','legacy_coordinates_and_sampling_differ','provider_final_truth_is_not_market_contract_resolution','no_exact_WRH_substitution','no_automatic_weight_changes','60_day_rolling_window'])
        report['availability_checks'] = {k:dict(v) for k,v in availability.items()}
    atomic(output/'latest.json',report)
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--plan',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=run(a.root,a.plan,a.output,datetime.now(timezone.utc))
    print(json.dumps({k:r[k] for k in ('epoch_utc','selected_forecast_cases','scored_cases','pending','health')}))
    return 2 if any(v['status'] in {'unavailable','stale_or_empty'} for v in r['health'].values()) else 0

if __name__=='__main__':raise SystemExit(main())
