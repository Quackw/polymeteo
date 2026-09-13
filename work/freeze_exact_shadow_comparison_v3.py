"""Freeze existing late-day candidate outputs before outcomes, without fitting."""
from datetime import datetime,timezone,timedelta
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from work.build_late_day_probability_calibration_shadow_v1 import build_report
from work.exact_boundary_source_archive_v2 import load_receipt
from work.run_exact_boundary_cohort_v2 import atomic_write


def code_identity():
    names=('work/freeze_exact_shadow_comparison_v3.py','core/late_day_probability_calibration.py',
           'work/build_late_day_probability_calibration_shadow_v1.py',
           'config/late_day_probability_calibration_shadow_v1.contract')
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names}


def freeze(root):
    root=Path(root);output=root/'shadow_comparison';output.mkdir(exist_ok=True)
    protocol_path=output/'protocol.json';now=datetime.now(timezone.utc)
    if not protocol_path.exists():
        contract=json.loads((ROOT/'config/late_day_probability_calibration_shadow_v1.contract').read_text())
        protocol=dict(activation_boundary_utc=now.isoformat(),stop_at_utc=(now+timedelta(days=7)).isoformat(),
            code_identity=code_identity(),candidate_contract=contract,
            primary_target='FINAL_DAILY_MAXIMUM_COMPLETE_DISTRIBUTION',
            comparisons=['unchanged_base','existing_late_day_shadow','persist_current_bucket'],
            sampling='first usable forecast per station/market-day/14-or-16 local anchor; paired same-input comparisons',
            evaluation='official exact-token payouts; Brier and log-loss; calendar-day grouping; all exclusions reported',
            fitting_allowed=False,entry_authorized=False,confidence='UNCALIBRATED',
            promotion='No automatic promotion. Original independent paper cohort still requires >=20 closes and positive PnL without largest winner.')
        atomic_write(protocol_path,protocol)
    protocol=json.loads(protocol_path.read_text())
    if protocol['code_identity']!=code_identity():
        raise ValueError('frozen shadow protocol changed; start a separate evaluation')
    state_path=output/'state.json';state=json.loads(state_path.read_text()) if state_path.exists() else dict(processed=[],samples={},exclusions={})
    boundary=datetime.fromisoformat(protocol['activation_boundary_utc']);stop=datetime.fromisoformat(protocol['stop_at_utc'])
    collection=json.loads((root/'state.json').read_text())
    if now<stop:
        for cycle in collection['cycles']:
            source=cycle['sources'].get('forecast')
            if not source:continue
            sha=source['source_receipt']['source_sha256']
            if sha in state['processed']:continue
            state['processed'].append(sha)
            _,raw=load_receipt(root/'primary_archive',sha);payload=json.loads(raw)
            generated=datetime.fromisoformat(payload['generated_at_utc'].replace('Z','+00:00'))
            if generated<boundary or not 0<=(now-generated).total_seconds()<=600:
                reason='PRE_PROTOCOL_OR_STALE_INPUT';state['exclusions'][reason]=state['exclusions'].get(reason,0)+1;continue
            report=build_report(payload,protocol['candidate_contract'],generated_at=now)
            for row in report['events']:
                if row['application_status']!='APPLIED':
                    for reason in row['reasons']:state['exclusions'][reason]=state['exclusions'].get(reason,0)+1
                    continue
                key='|'.join((row['station'],row['local_date'],str(row['adjustment']['local_hour'])))
                if key in state['samples']:continue
                event=next(e for e in payload['events'] if e['icao']==row['station'] and e['local_date']==row['local_date'])
                state['samples'][key]=dict(frozen_at_utc=now.isoformat(),forecast_source_sha256=sha,
                    candidate=row,baseline_rows=event['probability_surface']['rows'],
                    entry_authorized=False,confidence='UNCALIBRATED')
    atomic_write(state_path,state)
    summary=dict(created_at_utc=now.isoformat(),activation_boundary_utc=protocol['activation_boundary_utc'],
        frozen_predictions=len(state['samples']),processed_inputs=len(state['processed']),exclusions=state['exclusions'],
        entry_authorized=False,confidence='UNCALIBRATED')
    atomic_write(output/'latest.json',summary)
    return summary


if __name__=='__main__':
    print(json.dumps(freeze(ROOT/'outputs/exact_calibration_history_v3_current'),indent=2))
