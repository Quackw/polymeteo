#!/usr/bin/env python3
"""Replay delivered physics snapshots with one optional source group removed."""
import gzip,hashlib,importlib.util,json,sys
from pathlib import Path
from collections import Counter,defaultdict
from dataclasses import fields,replace,MISSING
from datetime import datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo
from measure_forecast_source_value_v2 import load_truth,utc,number,paired
ROOT=Path('outputs/source_value_stage2_2026-09-07')
spec=importlib.util.spec_from_file_location('frozen_physics',ROOT/'physics_core_deployed68.py');mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
Snapshot=mod.AviationWeatherSnapshot;evaluate=mod.evaluate_aviation_weather
truth,_=load_truth(ROOT/'frozen68');counts=Counter();selected={};prefix_digest=hashlib.sha256()
for raw in gzip.open(ROOT/'physics_history.jsonl.gz','rb'):
 prefix_digest.update(raw)
 try:r=json.loads(raw)
 except ValueError:counts['invalid_json_lines']+=1;continue
 if not isinstance(r,dict):continue
 counts['rows']+=1;key=r.get('icao'),r.get('local_date');snapshot=r.get('weather_snapshot',{});at=utc(r.get('recorded_at_utc'));cut=utc(r.get('source_cutoff_utc'))
 if key not in truth or not snapshot or at is None or cut is None:continue
 if at<cut:counts['invalid_delivery_order']+=1;continue
 if at-cut>timedelta(minutes=5):counts['delayed_processing_excluded']+=1;continue
 start=datetime.combine(datetime.fromisoformat(key[1]).date(),time.min,ZoneInfo(truth[key]['timezone']))
 for hour in [6,12,18]:
  deadline=(start+timedelta(hours=hour)).astimezone(timezone.utc)
  if not timedelta(0)<=deadline-at<=timedelta(hours=2):continue
  idx=(*key,hour)
  if idx not in selected or at>utc(selected[idx]['recorded_at_utc']):selected[idx]=r
fields_by_name={f.name:f for f in fields(Snapshot)}
groups={
 'forecast_enrichment':{'cloud_cover_pct','low_cloud_pct','shortwave_wm2','clear_sky_shortwave_wm2','cloud_cover_change_30m_pct','shortwave_change_30m_wm2','humidity_pct','precip_mm_h','precip_probability_pct','cape_jkg','lifted_index','t850_c','t925_c','boundary_layer_height_m','surface_soil_moisture_m3m3','forecast_snow_depth_m','forecast_visibility_m'},
 'aerosol':{'pm10_ugm3','pm2_5_ugm3','dust_ugm3','aerosol_optical_depth_550nm','solar_attenuation_candidate'},
 'marine':{'sea_surface_temperature_c','sea_level_height_msl_m','marine_grid_distance_km','coastal_context_available','direction_to_sea_deg','onshore_wind_alignment_deg','land_sea_temperature_contrast_c','sea_breeze_candidate','sea_breeze_evidence'},
 'cloud_images':{k for k in fields_by_name if k.startswith('satellite_') and not k.startswith('satellite_precipitation_')},
 'storm':{k for k in fields_by_name if k.startswith(('radar_','lightning_','satellite_precipitation_'))},
 'weather_events':{'visibility_sm','observed_precip_1h_mm','observed_snow_depth_mm','weather_event_flags','recent_precipitation_60m','minutes_since_precipitation','recent_thunderstorm_60m'}|{k for k in fields_by_name if k.startswith('weather_event_deltas_')},
}
def defaults(names):
 out={}
 for name in names:
  f=fields_by_name[name];out[name]=f.default if f.default is not MISSING else f.default_factory()
 return out
metrics=defaultdict(Counter);sets=defaultdict(list)
for (station,day,hour),r in selected.items():
 s=Snapshot(**{k:v for k,v in r['weather_snapshot'].items() if k in fields_by_name});full=evaluate(s).to_dict()
 stored=r.get('decision',{})
 if full!=stored:counts['replayed_decision_differs_from_recorded_excluded']+=1;continue
 counts['exact_replay_cases']+=1
 base_gain=number(full.get('remaining_gain_median_c'));current=number(s.current_temp_c);observed=number(s.observed_max_c);actual=truth[station,day]['actual']
 for name,names in groups.items():
  empty=defaults(names)
  reduced=evaluate(replace(s,**empty)).to_dict();m=metrics[name];m['cases']+=1
  m['cases_with_nondefault_input']+=any(getattr(s,k)!=v for k,v in empty.items())
  m['any_decision_field_changed']+=full!=reduced
  m['gate_changed']+=full['recommended_gate']!=reduced['recommended_gate']
  m['verdict_changed']+=full['verdict']!=reduced['verdict']
  m['median_gain_changed']+=full['remaining_gain_median_c']!=reduced['remaining_gain_median_c']
  gain=number(reduced.get('remaining_gain_median_c'))
  if None in [base_gain,gain,current,observed]:continue
  if observed>actual+0.51:m['observed_floor_above_truth_excluded']+=1;continue
  sets[f'{hour}h:without_{name}'].append(dict(station=station,day=day,actual=actual,baseline=max(observed,current+base_gain),candidate=max(observed,current+gain)))
out={'schema_version':'physics_source_value_v2','counts':dict(counts),'input_uncompressed_sha256':prefix_digest.hexdigest(),
 'core_sha256':hashlib.sha256((ROOT/'physics_core_deployed68.py').read_bytes()).hexdigest(),
 'component_effect':{k:dict(v) for k,v in metrics.items()},'paired_tmax':{k:paired(v,'baseline','candidate') for k,v in sets.items()},
 'limits':['recorded_snapshots_only','exact_current_core_replay_required','delivery_before_fixed_local_cutoff','processing_delay_at_most_5min','latest_snapshot_within_2h','not_trade_pnl_or_gate_utility','defaulting_one_group_may_remove_cross_source_merged_fields','remaining_gain_inherited_from_upstream_model']}
(ROOT/'physics_source_value.json').write_text(json.dumps(out,indent=2));print(json.dumps({'counts':out['counts'],'component_effect':out['component_effect']}))
