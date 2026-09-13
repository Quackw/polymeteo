#!/usr/bin/env python3
"""Publish isolated station-correction candidates against existing IFS/AIFS exports."""
import argparse
from datetime import datetime,timezone
import hashlib,json,math,sys
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.free_station_model_v1 import predict,timestamp
from core.active_station_scope_v1 import PAUSED_STATIONS
from forecast.free_source_fields_v1 import atomic_json


def build(root,calibration_path,as_of):
    calibration=json.loads(calibration_path.read_text())
    cutoff=timestamp(as_of)
    if calibration.get('shadow_only') is not True or calibration.get('decision_influence') is not False or timestamp(calibration['as_of_utc'])>cutoff:raise ValueError('invalid calibration contract/time')
    selected={};manifest=[];rejected=0;source_inputs={}
    for model in ['ifs','aifs']:
        path=root/f'outputs/models/{model}_tmax_shadow.jsonl'
        raw=path.read_bytes();manifest.append({'path':str(path.relative_to(root)),'sha256':hashlib.sha256(raw).hexdigest()})
        source_inputs[model]=raw.decode()
        for line in raw.splitlines():
            r=json.loads(line);station=r['icao']
            if station in PAUSED_STATIONS:continue
            try:
                issued=timestamp(r['generated_at_utc']);cycle=timestamp(r['cycle_utc'])
                if r.get('model')!=model or r.get('mode')!='shadow_only' or r.get('live_trading_allowed') is not False or r.get('full_day_coverage') is not True:raise ValueError('input contract')
                if not math.isfinite(float(r['tmax_c'])) or not cycle<=issued<=cutoff or (cutoff-cycle).total_seconds()>48*3600:raise ValueError('input time/value')
                if r['local_date']<cutoff.astimezone(ZoneInfo(r['tz'])).date().isoformat():continue
            except (ValueError,TypeError,KeyError):rejected+=1;continue
            key=station,r['local_date'],model
            if key not in selected or issued>timestamp(selected[key]['generated_at_utc']):selected[key]=r
    rows=[]
    for station,day in sorted({(s,d) for s,d,_ in selected}):
        pair={m:selected.get((station,day,m)) for m in ['ifs','aifs']}
        if not all(pair.values()):continue
        a,b=pair.values()
        if a['tz']!=b['tz']:continue
        local=cutoff.astimezone(ZoneInfo(a['tz']))
        hour=max(h for h in [0,6,12] if h<=local.hour) if day==local.date().isoformat() else 0
        cells=[(key,c) for key,c in calibration['cells'].items() if key.startswith(station+'|'+str(hour)+'|')]
        for key,c in cells:
            prediction=predict({m:r['tmax_c'] for m,r in pair.items()},c)
            rows.append({'station':station,'local_date':day,'timezone':a['tz'],'calibration_local_hour':hour,'calibration_target_family':c['truth_family'],'forecast_cycle_utc':{m:r['cycle_utc'] for m,r in pair.items()},'source_available_at_utc':{m:r['generated_at_utc'] for m,r in pair.items()},'lead_count':{m:r.get('lead_count') for m,r in pair.items()},'calibration_station_days':c['station_days'],**prediction})
    return {'schema_version':'free_station_baseline_snapshot_v1','generated_at_utc':cutoff.isoformat(),'shadow_only':True,'decision_influence':False,'live_trading_allowed':False,'promotion_status':'NOT_PROMOTED_NO_GAIN_OVER_PRIOR_BIAS_REFERENCE','rows':rows,'rejected_input_rows':rejected,'source_manifest':manifest,'source_inputs_jsonl':source_inputs,'calibration_sha256':hashlib.sha256(calibration_path.read_bytes()).hexdigest(),'limits':['research_variants_by_target_family_not_market_assignment','sparse_IFS_AIFS_maxima_inherit_existing_product_contract','no_GFS_ICON_weight_promotion_without_history','not_trading_probability_passport','static_calibration_refit_required_before_long_running_use']}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--calibration',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--as-of');a=p.parse_args()
    r=build(a.root,a.calibration,a.as_of or datetime.now(timezone.utc).isoformat());atomic_json(a.output,r);print(json.dumps({'rows':len(r['rows']),'status':r['promotion_status'],'rejected':r['rejected_input_rows']}))
