"""Local outcome-only observer for calibration; no trades or weather requests."""
import argparse
from datetime import datetime,timezone,timedelta
from collections import Counter
import fcntl
import json
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from work.score_exact_calibration_history_v3 import build
from work.score_exact_market_outcomes_v3 import score_market
from work.exact_boundary_transport_v2 import mirror_gamma_event
from work.exact_boundary_source_archive_v2 import load_receipt
from work.run_exact_boundary_cohort_v2 import atomic_write
from work.freeze_exact_shadow_comparison_v3 import freeze
from work.score_exact_shadow_comparison_v3 import evaluate


def refresh(root):
    root=Path(root);shadow=freeze(root);report=build(root);collection=json.loads((root/'state.json').read_text())
    output=root/'official_market_scores';output.mkdir(exist_ok=True)
    index_path=output/'sources.json';index=json.loads(index_path.read_text()) if index_path.exists() else {}
    now=datetime.now(timezone.utc);requests=0;errors=[];rows=[];forecasts={};contracts={}
    for prediction in report['rows']:
        fsha=prediction['forecast_source_sha256'];rsha=prediction['rules_source_sha256']
        if fsha not in forecasts:
            _,raw=load_receipt(root/'primary_archive',fsha);forecasts[fsha]=json.loads(raw)['events']
        event=next(e for e in forecasts[fsha] if e['icao']==prediction['station'] and e['local_date']==prediction['market_date'])
        if rsha not in contracts:
            _,raw=load_receipt(root/'primary_archive',rsha);contracts[rsha]=json.loads(raw)['rows']
        matching=[c for c in contracts[rsha] if c.get('event_slug')==event['event_slug'] and c.get('icao')==prediction['station'] and c.get('local_date')==prediction['market_date']]
        if len(matching)!=1:
            rows.append(dict(station=prediction['station'],market_date=prediction['market_date'],status='AMBIGUOUS_RULES'));continue
        contract=matching[0];slug=event['event_slug'];prior=index.get(slug,{})
        day_finished=now.astimezone(ZoneInfo(contract['configured_timezone'])).date().isoformat()>prediction['market_date']
        last=datetime.fromisoformat(prior['attempted_at_utc']) if prior.get('attempted_at_utc') else None
        if day_finished and requests<12 and (last is None or (now-last).total_seconds()>=3600):
            requests+=1;prior=dict(prior,attempted_at_utc=now.isoformat());index[slug]=prior
            atomic_write(index_path,index)
            try:
                response=mirror_gamma_event(slug,mirror_dir=output/'mirror',archive=output/'primary_archive')
                sha=response['source_receipt']['source_sha256']
                prior.setdefault('source_sha256s',[])
                if sha not in prior['source_sha256s']:
                    prior['source_sha256s'].append(sha)
            except Exception as exc:
                errors.append(dict(event_slug=slug,error=type(exc).__name__))
            atomic_write(index_path,index)
        scores=[]
        for sha in prior.get('source_sha256s',[]):
            result=score_market(event,output/'primary_archive',sha,decision_at_utc=prediction['decision_at_utc'])
            if result['status']=='SCORED_OFFICIAL_MARKET':
                scores.append(result)
        winners={s['winning_token_id'] for s in scores}
        row={k:prediction[k] for k in ('station','market_date','decision_local','forecast_source_sha256','decision_at_utc')}
        if len(winners)>1:
            row.update(status='CONFLICTING_OFFICIAL_WINNERS',entry_authorized=False)
        elif scores:
            row.update(scores[0])
        else:
            row.update(status='WAITING_FOR_OFFICIAL_MARKET' if day_finished else 'MARKET_DAY_NOT_FINISHED',entry_authorized=False)
        rows.append(row)
    scored=[r for r in rows if r['status']=='SCORED_OFFICIAL_MARKET']
    result=dict(created_at_utc=now.isoformat(),dataset_id=collection['dataset_id'],requests=requests,errors=errors,
        status_counts=dict(Counter(r['status'] for r in rows)),rows=rows,
        scored_station_days=len({(r['station'],r['market_date']) for r in scored}),
        entry_authorized=False,orders_sent=False,profit_proven=False,
        stop_at_utc=(datetime.fromisoformat(collection['stop_at_utc'])+timedelta(days=2)).isoformat())
    result['shadow_comparison']=dict(frozen_predictions=shadow['frozen_predictions'],paired_predictions=(evaluate(root,index) or {}).get('paired_predictions',0))
    atomic_write(output/'latest.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--watch',action='store_true');args=parser.parse_args()
    root=ROOT/'outputs/exact_calibration_history_v3_current'
    with (root/'.market_scores.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while True:
            result=refresh(root)
            print(json.dumps({k:v for k,v in result.items() if k!='rows'}),flush=True)
            if not args.watch or datetime.now(timezone.utc)>=datetime.fromisoformat(result['stop_at_utc']):
                break
            time.sleep(600)


if __name__=='__main__':
    main()
