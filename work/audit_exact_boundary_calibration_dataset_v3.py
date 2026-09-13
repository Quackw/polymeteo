"""Assess existing frozen reached/next predictions, without fitting a new model."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from work.build_reached_vs_next_calibration_shadow_v1 import validate_state, parse_time, calibrate_probability


def contains(interval, value):
    return ((interval['low'] is None or value >= interval['low'])
            and (interval['high'] is None or value < interval['high']))


def metrics(rows):
    n = len(rows)
    if not n:
        return {'n': 0}
    return dict(n=n, dates=len({r['local_date'] for r in rows}),
        mean_base_next=sum(r['base_next'] for r in rows)/n,
        mean_calibrated_next=sum(r['calibrated_next'] for r in rows)/n,
        actual_next_or_hotter=sum(r['next_or_hotter'] for r in rows)/n,
        actual_exact_next=sum(r['exact_next'] for r in rows)/n,
        overshot_next=sum(r['overshot_next'] for r in rows),
        base_brier=sum((r['base_next']-r['next_or_hotter'])**2 for r in rows)/n,
        calibrated_brier=sum((r['calibrated_next']-r['next_or_hotter'])**2 for r in rows)/n,
        always_stay_brier=sum(r['next_or_hotter'] for r in rows)/n,
        always_next_brier=sum(1-r['next_or_hotter'] for r in rows)/n)


def audit():
    path = ROOT/'outputs/exact_boundary_repair_v3/calibration_inputs/reached_next_state.json'
    raw = path.read_bytes()
    state = validate_state(json.loads(raw))
    samples = list(state['samples'].values())
    if len({r['station_day_id'] for r in samples}) != len(samples):
        raise ValueError('duplicate station-days')
    resolved = [r for r in samples if r['status']=='RESOLVED']
    rows=[]
    for sample in resolved:
        actual=sample['official_daily_max_c']
        reached=sample['reached_bucket']['bucket_interval_c']
        nxt=sample['next_native_bucket']['bucket_interval_c']
        clocks=[parse_time(sample[k]) for k in ('observed_at_utc','frozen_at_utc','resolved_at_utc')]
        if not all(clocks) or not clocks[0] <= clocks[1] <= clocks[2]:
            raise ValueError('noncausal sample '+sample['station_day_id'])
        interval_gap = nxt['low'] - reached['high'] if nxt['low'] is not None and reached['high'] is not None else None
        outcome=int(not contains(reached,actual))
        if outcome != sample['outcome_next_or_hotter']:
            raise ValueError('outcome mismatch')
        base=sample['base_probability_next_or_hotter'];cal=sample['calibrated_probability_next_or_hotter']
        score_difference=max(abs((base-outcome)**2-sample['base_brier']), abs((cal-outcome)**2-sample['calibrated_brier']))
        prior=[r for r in resolved if parse_time(r['resolved_at_utc']) <= clocks[0]]
        recomputed=calibrate_probability(sample['base_probability_reached_final'],phase=sample['phase'],verdict=sample.get('fifth_layer_verdict',''),prior_samples=prior)
        rows.append(dict(station_day_id=sample['station_day_id'],local_date=sample['local_date'],
            frozen_at_utc=sample['frozen_at_utc'],phase=sample['phase'],
            source_basis=sample['source_authority_receipt']['basis'],
            base_next=base,calibrated_next=cal,next_or_hotter=outcome,
            stored_score_absolute_difference=score_difference, interval_gap_c=interval_gap,
            exact_next=int(contains(nxt,actual)),overshot_next=int(nxt['high'] is not None and actual>=nxt['high']),
            calibration_replay_absolute_difference=abs(recomputed['probability_next_or_hotter']-cal),
            calibration_reproduced_from_current_prior_state=abs(recomputed['probability_next_or_hotter']-cal)<1e-9))
    by_source=defaultdict(list);by_phase=defaultdict(list);by_date=defaultdict(list)
    for row in rows:
        by_source[row['source_basis']].append(row);by_phase[row['phase']].append(row);by_date[row['local_date']].append(row)
    result=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),source_sha256=hashlib.sha256(raw).hexdigest(),
        source_updated_at_utc=state['updated_at_utc'],status_counts=dict(Counter(r['status'] for r in samples)),
        maximum_stored_score_difference=max(r['stored_score_absolute_difference'] for r in rows),
        nonzero_interval_gap_count=sum(r['interval_gap_c'] != 0 for r in rows),
        summary=metrics(rows),by_source={k:metrics(v) for k,v in by_source.items()},
        by_phase={k:metrics(v) for k,v in by_phase.items()},by_date={k:metrics(v) for k,v in sorted(by_date.items())},
        maximum_calibration_replay_difference=max(r['calibration_replay_absolute_difference'] for r in rows),
        calibration_replay_matches=sum(r['calibration_reproduced_from_current_prior_state'] for r in rows),
        rows=rows, exact_probability_calibration_proven=False,entry_authorized=False,
        limitations=['Derived state integrity checked; primary forecast and official payload hashes not independently recovered in this audit.',
            'No exact-next forecast probability stored: binary next-or-hotter calibration cannot authorize Exact YES.',
            '26 quarantined source contradictions and all pending samples remain separate; not scored as successful predictions.',
            'Station local timezone/time-of-day and at-entry market source contract are absent from sample schema.',
            'Calendar-day grouping is reported; station-days are not assumed statistically independent.',
            'Current-prior replay may differ from original frozen receipt if state changed later; mismatch is not automatically leakage.'])
    target=ROOT/'outputs/exact_boundary_repair_v3/calibration_dataset_audit.json'
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','by_date','limitations')},indent=2))


if __name__=='__main__':
    audit()
