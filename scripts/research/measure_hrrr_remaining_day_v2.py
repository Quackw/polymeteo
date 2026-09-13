#!/usr/bin/env python3
"""HRRR remaining-day comparison with an actually delivered observed floor."""
import gzip,json
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo
from measure_forecast_source_value_v2 import load_truth,utc,number,paired
ROOT=Path('outputs/source_value_stage2_2026-09-07');truth,_=load_truth(ROOT/'frozen68')
base={}
for l in (ROOT/'forecast_source_value_extended.rows.jsonl').open():
 r=json.loads(l);base[r['station'],r['day'],r['local_hour']]=r
floors={}
for l in gzip.open(ROOT/'physics_history.jsonl.gz','rt'):
 try:r=json.loads(l)
 except ValueError:continue
 key=r.get('icao'),r.get('local_date');at=utc(r.get('recorded_at_utc'));s=r.get('weather_snapshot',{});floor=number(s.get('observed_max_c'));obs=utc(s.get('observed_at_utc'))
 if key not in truth or at is None or obs is None or floor is None or obs>at:continue
 for hour in [6,12]:
  idx=(*key,hour)
  if idx not in base:continue
  cut=utc(base[idx]['cutoff_utc'])
  if not timedelta(0)<=cut-at<=timedelta(hours=2):continue
  if idx not in floors or at>floors[idx]['at']:floors[idx]={'at':at,'floor':floor,'obs':obs}
selected={};counts=Counter()
for l in (ROOT/'frozen68/outputs/us_hrrr_shadow_history.jsonl').open():
 r=json.loads(l);key=r.get('station'),r.get('local_date');at=utc(r.get('generated_at_utc'));cycle=utc(r.get('cycle_utc'));v=number(r.get('tmax_c'))
 if key not in truth or None in [at,cycle,v] or cycle>at:continue
 zone=ZoneInfo(truth[key]['timezone'])
 if r.get('coverage_end_local') not in ['23:00','23:59']:counts['does_not_reach_day_end']+=1;continue
 try:start=datetime.fromisoformat(key[1]+'T'+r['coverage_start_local']).replace(tzinfo=zone).astimezone(timezone.utc)
 except (ValueError,KeyError):continue
 for hour in [6,12]:
  idx=(*key,hour)
  if idx not in base or idx not in floors:continue
  cut=utc(base[idx]['cutoff_utc']);floor=floors[idx]
  if at>cut or cut-cycle>timedelta(hours=12) or start>floor['obs']:continue
  if idx not in selected or at>selected[idx]['at']:selected[idx]={'at':at,'value':v}
sets=defaultdict(list)
for idx,r in selected.items():
 b=base[idx];floor=floors[idx]['floor']
 if floor>b['actual']+0.51:counts['floor_above_official_truth']+=1;continue
 common=dict(station=idx[0],day=idx[1],actual=b['actual'],baseline=max(floor,b['baseline']))
 sets[f'{idx[2]}h:hrrr_remaining_day'].append(dict(common,candidate=max(floor,r['value'])))
 sets[f'{idx[2]}h:hrrr_equal_third'].append(dict(common,candidate=max(floor,(2*b['baseline']+r['value'])/3)))
out={'counts':dict(counts),'comparisons':{k:paired(v,'baseline','candidate') for k,v in sets.items()},'limits':['no_hole_between_delivered_observed_floor_and_hrrr_start','hrrr_must_reach_23h','12h_max_cycle_age','floor_from_delivered_physics_snapshot','not_cycle_matched_or_production_blend','no_pnl_claim']}
(ROOT/'hrrr_remaining_day_value.json').write_text(json.dumps(out,indent=2));print(json.dumps(out))
