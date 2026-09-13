"""Offline paired diagnostic; never promotes WU sampled history to settlement truth."""
import csv,gzip,json,hashlib,datetime as dt
from collections import defaultdict,Counter
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]

def compare(root=ROOT):
 out=root/'reports/analysis/iem_us_heating_v1/paired_reference';out.mkdir(parents=True,exist_ok=True)
 paths=[root/'reports/analysis/iem_us_heating_v1/baseline.json',root/'reports/analysis/iem_us_heating_v1/day_coverage.csv',root/'data/processed/station_observations/iem_us_heating_v1.csv',root/'outputs/profit_causal_dataset_v1_2026-09-08/hko_adapter_repaired/cases.jsonl.gz']
 baseline=json.loads(paths[0].read_text());days={(r['station'],r['local_date']):r for r in csv.DictReader(paths[1].open())};obs=defaultdict(list)
 for r in csv.DictReader(paths[2].open()):obs[r['station'],r['local_date']].append((dt.datetime.fromisoformat(r['observed_at_utc']),float(r['temperature_c'])))
 cases=[json.loads(s) for s in gzip.open(paths[3],'rt')]
 # Conflicting label versions invalidate a whole station-day, not just the inconvenient row.
 labels=defaultdict(set)
 for r in cases:
  o=r.get('outcome') or {}
  if o.get('source_family')=='wu_web_history_station_observations' and o.get('final_tmax_c') is not None:labels[r['station'],r['target_date']].add(float(o['final_tmax_c']))
 pairs=[];excluded=Counter();seen=set()
 for r in cases:
  key=r['station'],r['target_date']
  if r['station'] not in {'KATL','KMIA','KDAL','KAUS','KHOU'}:continue
  reason=None;o=r.get('outcome') or {};ref=(r.get('reference_predictions') or {}).get('saved_calibrated_mean_c')
  cutoff=dt.datetime.fromisoformat(r['feature_cutoff_utc']);local=cutoff.astimezone(ZoneInfo(r['timezone']))
  if key[1]<baseline['holdout_start']:reason='before_frozen_holdout'
  elif local.date().isoformat()!=key[1]:reason='not_same_local_day'
  elif not 8<=local.hour<=20:reason='outside_trained_hours'
  elif key not in days or days[key]['eligible']!='True':reason='iem_day_incomplete_or_missing'
  elif o.get('source_family')!='wu_web_history_station_observations' or o.get('final_tmax_c') is None:reason='wu_label_missing'
  elif len(labels[key])!=1:reason='conflicting_wu_labels'
  elif ref is None:reason='saved_prediction_missing'
  prior=sorted((t,v) for t,v in obs.get(key,[]) if t<=cutoff)
  if reason is None and (not prior or (cutoff-prior[-1][0]).total_seconds()>900):reason='iem_cutoff_stale'
  param=baseline['parameters'].get(key[0]+'|'+str(local.hour))
  if reason is None and not param:reason='no_trained_parameter'
  identity=(key,cutoff.isoformat())
  if reason is None and identity in seen:reason='duplicate_station_cutoff'
  if reason:excluded[reason]+=1;continue
  seen.add(identity)
  high=max(v for t,v in prior);pred=high+param['median_remaining_gain_c'];target=float(o['final_tmax_c']);sample=float(days[key]['sampled_daily_max_c'])
  pairs.append(dict(station=key[0],local_date=key[1],cutoff_utc=cutoff.isoformat(),case_id=r['case_id'],local_hour_bucket=local.hour,iem_known_high_c=high,iem_prediction_c=pred,saved_legacy_prediction_c=float(ref),wu_history_sampled_max_c=target,iem_sampled_max_c=sample,iem_error_vs_wu_c=abs(pred-target),legacy_error_vs_wu_c=abs(float(ref)-target),iem_minus_wu_sampled_max_c=sample-target,label_sha256=o.get('label_row_sha256'),archive_sha256=r['evidence'].get('archive_sha256'),official_settlement_proven=False,historical_iem_receipt_proven=False,current_production_comparison=False))
 scores=[]
 for station in sorted({r['station'] for r in pairs}):
  groups=defaultdict(list)
  for r in pairs:
   if r['station']==station:groups[r['local_date']].append(r)
  scores.append(dict(station=station,days=len(groups),cutoffs=sum(map(len,groups.values())),iem_mae_vs_wu_c=mean(mean(r['iem_error_vs_wu_c'] for r in g) for g in groups.values()),legacy_mae_vs_wu_c=mean(mean(r['legacy_error_vs_wu_c'] for r in g) for g in groups.values()),mean_iem_minus_wu_max_c=mean(g[0]['iem_minus_wu_sampled_max_c'] for g in groups.values())))
 with (out/'pairs.csv').open('w',newline='') as f:
  if pairs:w=csv.DictWriter(f,fieldnames=list(pairs[0]));w.writeheader();w.writerows(pairs)
 report=dict(status='RETROSPECTIVE_PROXY_COMPARISON',holdout_start=baseline['holdout_start'],pairs=len(pairs),scores=scores,exclusions=dict(excluded),official_settlement_pairs=0,current_production_pairs=0,decision_influence=False,method='Exact same archived cutoff; IEM past observations plus frozen local-hour median gain. Equal station-day weighting. IEM availability then unknown; legacy calibration causality not reaudited.',inputs=[dict(path=str(p.relative_to(root)),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in paths])
 (out/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':compare()
