"""Bounded offline admission report for the isolated ten-city paper strategy."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.ten_city_paper_admission_v1 import evaluate


def load(path):
    with Path(path).open('rb') as f: raw=f.read(16*1024*1024+1)
    if len(raw)>16*1024*1024: raise ValueError('INPUT_TOO_LARGE')
    return json.loads(raw)


def build(snapshot,scope,authority,at):
    rows=[]
    for event in snapshot.get('events',[]):
        if event.get('icao') not in scope.get('active_stations',[]): continue
        event=dict(event,probability_formula_version=snapshot.get('probability_formula_version'))
        roles=dict(event.get('ladder_roles') or {})
        upper=roles.get('higher_step_1_yes') or {}
        matches=[b for b in event.get('market_ladder',[]) if isinstance(b,dict)
                 and b.get('side')=='NO' and upper.get('condition_id')
                 and b.get('condition_id')==upper.get('condition_id')
                 and b.get('bucket_interval_c')==upper.get('bucket_interval_c')
                 and b.get('event_slug')==event.get('event_slug')
                 and b.get('capture_generation_id')==event.get('capture_generation_id')]
        if len(matches)==1: roles['higher_step_1_no']=matches[0]
        event['ladder_roles']=roles
        for role in ('current_yes','higher_step_1_yes','higher_step_1_no'):
            rows.append(evaluate(event,role,scope,authority,None,at))
    return dict(schema_version='ten_city_paper_admission_v1',evaluated_at_utc=at.isoformat(),
        mode='ADMISSION_ONLY',rows=rows,reasons=dict(Counter(r for x in rows for r in x['reasons'])),
        admitted=sum(x['status']=='ADMITTED' for x in rows),orders_sent=False,positions_created=0,
        executor_connected=False,calibration_release_connected=False)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--scope',required=True)
    p.add_argument('--authority');p.add_argument('--output',required=True);args=p.parse_args()
    report=build(load(args.snapshot),load(args.scope),load(args.authority) if args.authority else None,datetime.now(timezone.utc))
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='rows'}))
