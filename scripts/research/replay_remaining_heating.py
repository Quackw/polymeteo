"""Replay preserved hourly curves, with immutable cutoff and explicit provenance."""
import json,sys,hashlib
from pathlib import Path
from collections import Counter,defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core.remaining_heating_state_v1 import remaining_curve,clock,number
from core.remaining_heating_score_v1 import score
from zoneinfo import ZoneInfo
from core.remaining_heating_state_v1 import ZONES

P=Path(__file__).resolve().parent
def run(data):
    observations=defaultdict(list);predictions=[];refusals=Counter()
    now=max(r['report']['generated_at_utc'] for r in data['runs'])
    from core.airport_observation_journal_v1 import validate_saved
    journal_accepted = 0
    for row in data.get('observation_journal', []):
        if validate_saved(row, ZONES, now):
            observations[(row['station'], row['local_date'])].append(row)
            journal_accepted += 1
        else:
            refusals['JOURNAL_OBSERVATION_INVALID'] += 1
    for run in data['runs']:
        report=run['report'];cut=report['generated_at_utc']
        for e in report['events']:
            st=e['station'];day=e['local_date'];o=e['observation_state'].get('observation')
            if not o:refusals['NO_BOUND_OBSERVATION']+=1;continue
            at=clock(o.get('observed_at_utc'));rec=clock(o.get('received_at_utc'))
            if not (st in ZONES and o.get('station')==st and at and rec and at<=rec<=clock(cut)
                    and at.astimezone(ZoneInfo(ZONES[st])).date().isoformat()==day
                    and clock(cut).astimezone(ZoneInfo(ZONES[st])).date().isoformat()==day
                    and number(o.get('temperature_c'))):
                refusals['BOUND_OBSERVATION_INVALID']+=1;continue
            observations[(st,day)].append(o)
            if (clock(cut)-at).total_seconds()>1800:
                refusals['OBSERVATION_STALE']+=1;continue
            for m in e['models']:
                sha=m.get('curve_sha256');f=data['curves'].get(sha)
                if not f:refusals['MISSING_CURVE']+=1;continue
                raw=json.dumps(f,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
                if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('CURVE_HASH_MISMATCH')
                if f['pair_id']!=report['pair_id'] or f['model']!=m['model']:
                    refusals['PAIR_IDENTITY_MISMATCH']+=1;continue
                v=remaining_curve(f,st,day,cut,o['observed_at_utc'])
                if v['status']!='AVAILABLE_RESEARCH':refusals[v['reason']]+=1;continue
                pred=dict(station=st,day=day,cutoff=cut,observation=o,model=m['model'],
                    calculation_id='RECONSTRUCTED_CURRENT_FORMULA',curve_sha256=sha,
                    remaining_heating_c=max(0.,v['modeled_change_from_observation_c']),
                    predicted_peak_at_utc=v['remaining_peak_at_utc'],
                    original_version=report.get('calculation_id','UNKNOWN'),
                    observation_provenance='SAVED_NORMALIZED_RECORD_RAW_NOT_REVALIDATED')
                predictions.append(pred)
    scored=[dict(prediction=p,score=score(p,observations[(p['station'],p['day'])],
                data['curves'][p['curve_sha256']]['curve'],now)) for p in predictions]
    return scored,dict(archive_start=data['runs'][0]['received'],archive_end=now,
        curve_count=len(data['curves']),replayed=len(scored),refusals=dict(refusals),
        journal_label_observations=journal_accepted,
        interpretation='FORMULA_REPLAY_NOT_RAW_OBSERVATION_AUTHORITY_PROOF',
        calibration_fitted=False,decision_influence=False)

if __name__=='__main__':
    scored,receipt=run(json.loads((P/'archive.json').read_text()))
    (P/'predictions.json').write_text(json.dumps(scored))
    (P/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt))
