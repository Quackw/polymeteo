"""Paired official-market scores for outputs frozen before their outcomes."""
from copy import deepcopy
from datetime import datetime,timezone
import json
from pathlib import Path
from work.exact_boundary_source_archive_v2 import load_receipt
from work.score_exact_market_outcomes_v3 import score_market
from work.run_exact_boundary_cohort_v2 import atomic_write


def evaluate(root,index):
    root=Path(root);folder=root/'shadow_comparison';path=folder/'state.json'
    if not path.exists():return None
    state=json.loads(path.read_text());rows=[]
    for key,sample in state['samples'].items():
        _,raw=load_receipt(root/'primary_archive',sample['forecast_source_sha256']);payload=json.loads(raw)
        c=sample['candidate'];event=next(e for e in payload['events'] if e['icao']==c['station'] and e['local_date']==c['local_date'])
        variants={'unchanged_base':event,'existing_late_day_shadow':deepcopy(event)}
        variants['existing_late_day_shadow']['probability_surface']['rows']=c['candidate']['rows']
        current=(event.get('ladder_roles') or {}).get('current_yes') or {}
        matching=[i for i,r in enumerate(sample['baseline_rows']) if r['interval_c']==current.get('bucket_interval_c')]
        if len(matching)==1 and current.get('token_id'):
            persistence=deepcopy(event)
            for i,r in enumerate(persistence['probability_surface']['rows']):r['probability']=float(i==matching[0])
            variants['persist_current_bucket']=persistence
        attempts=[]
        for sha in index.get(event['event_slug'],{}).get('source_sha256s',[]):
            scores={name:score_market(v,root/'official_market_scores/primary_archive',sha,decision_at_utc=sample['frozen_at_utc']) for name,v in variants.items()}
            if all(s['status']=='SCORED_OFFICIAL_MARKET' for s in scores.values()):attempts.append(scores)
        record=dict(sample_id=key,station=c['station'],market_date=c['local_date'],anchor=c['adjustment']['local_hour'],
                    forecast_source_sha256=sample['forecast_source_sha256'],frozen_at_utc=sample['frozen_at_utc'],entry_authorized=False)
        winners={a['unchanged_base']['winning_token_id'] for a in attempts}
        if len(winners)>1:record['status']='CONFLICTING_OFFICIAL_WINNERS'
        elif attempts:record.update(status='PAIRED_OFFICIAL_SCORES',scores=attempts[0])
        else:record['status']='WAITING_FOR_CAUSAL_OFFICIAL_OUTCOME'
        rows.append(record)
    paired=[r for r in rows if r['status']=='PAIRED_OFFICIAL_SCORES']
    result=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),frozen_predictions=len(rows),paired_predictions=len(paired),
        paired_station_days=len({(r['station'],r['market_date']) for r in paired}),
        paired_calendar_dates=len({r['market_date'] for r in paired}),rows=rows,
        entry_authorized=False,confidence='UNCALIBRATED',profit_proven=False,
        scope='Predeclared shadow comparison only; no fitting or automatic promotion.')
    atomic_write(folder/'scores_latest.json',result)
    return result
