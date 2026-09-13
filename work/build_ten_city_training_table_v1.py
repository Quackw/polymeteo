"""Convert immutable forward captures to explicit eligible/pending training rows."""
import argparse,json,hashlib,math
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from work.record_ten_city_weather_validation_v1 import ZONES,clock

def canonical_family(value):
 # Explicit aliases of the same provider, not permission to substitute providers.
 return {'NOAA_WRH':'NOAA_WRH','noaa_wrh_timeseries':'NOAA_WRH',
         'HKO':'HKO','hko_daily_extract':'HKO'}.get(value,value)

def build(data):
 rows=[];seen=set()
 labels={}
 for batch in sorted(data['outcomes'],key=lambda x:x['received']):labels.update(batch['passports'])
 from core.ten_city_context_validation_v1 import label_for
 asof=max([x['received'] for x in data['outcomes']]+[x['received_at'] for x in data['captures']])
 for capture in sorted(data['captures'],key=lambda x:x['received_at']):
  for e in capture['events']:
   station=e['icao'];cutoff=clock(e.get('captured_at_utc'));ready=clock(capture['received_at']);day=e['local_date']
   if station not in ZONES or not cutoff or not ready or cutoff>ready:continue
   local=cutoff.astimezone(ZoneInfo(ZONES[station]))
   if day!=local.date().isoformat():continue
   key=(station,day,local.hour)
   if key in seen:continue
   seen.add(key);w=e.get('weather') or {};model=e.get('model') or {};fields=(w.get('heating_inputs') or {}).get('fields') or {}
   values={};issues=[]
   for k,f in fields.items():
    ob=clock(f.get('observed_at_utc'));rc=clock(f.get('received_at_utc'))
    if f.get('status')=='FRESH' and f.get('station')==station and ob and rc and ob<=rc<=cutoff and 0<=(cutoff-ob).total_seconds()<=1800:values[k]=f.get('value')
   if 'temperature_c' not in values:issues.append('NO_FRESH_TEMPERATURE')
   provenance=model.get('forecast_run_provenance') or {}
   if not provenance or any(not clock(p.get('generated_at_utc')) or clock(p['generated_at_utc'])>cutoff for p in provenance.values()):issues.append('FORECAST_PROVENANCE_INCOMPLETE')
   target=label_for(labels.get(station+'|'+day),station,day,asof)
   predictions={k:model[k] for k in ('forecast_mean_c','mean_true_tmax_c') if isinstance(model.get(k),(int,float)) and not isinstance(model[k],bool) and math.isfinite(model[k])}
   family_at_cutoff=(e.get('settlement_contract') or {}).get('official_source_family')
   if not family_at_cutoff:issues.append('TARGET_FAMILY_AT_CUTOFF_MISSING')
   if target and family_at_cutoff and canonical_family(family_at_cutoff)!=canonical_family(target['family']):issues.append('TARGET_FAMILY_MISMATCH')
   row=dict(station=station,day=day,cutoff=cutoff.isoformat(),ready=ready.isoformat(),hour=local.hour,mode='FORWARD_CAPTURE',input_sha256=capture['source_sha256'],features=values,predictions=predictions,forecast_provenance=provenance,target=target,target_family_at_cutoff=family_at_cutoff,issues=issues,training_eligible=bool(target and predictions and not issues),status='WAITING_LABEL' if not target else 'ELIGIBLE' if not issues and predictions else 'BLOCKED')
   # Diagnostic errors do not imply feature benefit or suitability for calibrated training.
   row['diagnostic_abs_errors_c']={k:abs(v-target['value_c']) for k,v in predictions.items()} if target else {}
   rows.append(row)
 return rows
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();raw=a.input.read_bytes();rows=build(json.loads(raw));a.output.mkdir(parents=True,exist_ok=True)
 (a.output/'training_rows.jsonl').write_text(''.join(json.dumps(r,allow_nan=False)+'\n' for r in rows))
 report=dict(input_sha256=hashlib.sha256(raw).hexdigest(),rows=len(rows),cities={s:sum(r['station']==s for r in rows) for s in ZONES},eligible=sum(r['training_eligible'] for r in rows),decision_influence=False)
 (a.output/'latest.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
