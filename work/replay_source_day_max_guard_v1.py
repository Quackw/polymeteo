"""Read-only archive adapter. No production admission or invented max clocks."""
import json,sys
from pathlib import Path
from collections import Counter,defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.source_day_max_guard_v1 import update_max

def adapt(record):
    e=record['event'];w=e.get('weather') or {};a=w.get('aviation_context') or {}
    h=a.get('station_day_high_water_evidence') or {}
    value=h.get('retained_station_day_high_water_c')
    # Explicit max identity only: a current-observation timestamp is not a max clock.
    obs=h.get('high_water_observation_utc');received=h.get('high_water_first_seen_at_utc')
    row=dict(station=h.get('station'),source=a.get('source'),temperature_c=value,
             observed_at=obs,received_at=received,settlement_eligible=False)
    missing=not (obs and received and h.get('high_water_source_observation_id') and
                 h.get('high_water_first_seen_status')=='PROVEN')
    zone=(w.get('wu_intraday_settlement_station_observation') or {}).get('timezone')
    # Do not infer timezone from station names or UTC offsets.
    if missing or not zone:
        return dict(status='UNPROVEN_MAX_PROVENANCE',station=e['icao'],day=e['local_date'])
    result=update_max({},row,station=e['icao'],day=e['local_date'],timezone=zone,
                      decision_at=record['generated'],required_settlement_source='UNPROVEN_RESOLUTION_BINDING')
    floor=(e.get('probability_surface') or {}).get('conditioning_floor_c')
    mismatch=(floor is not None and value is not None and abs(floor-value)>1e-6)
    return dict(status='ACCEPTED_OPERATIONAL_ONLY' if result['accepted'] else 'REJECTED_MAX_IDENTITY_OR_CLOCK',
                station=e['icao'],day=e['local_date'],floor=floor,operational=value,
                floor_differs_from_operational=mismatch,observation=obs,received=received,
                settlement_floor=result['settlement_floor_c'])

if __name__=='__main__':
    path=Path(sys.argv[1]);records=json.loads(path.read_text());results=[adapt(r) for r in records]
    (path.parent/'results.json').write_text(json.dumps(results,indent=2))
    groups=defaultdict(Counter)
    for r in results:groups[r['station']][r['status']]+=1
    summary=dict(records=len(results),stations=len(groups),statuses=dict(Counter(r['status'] for r in results)),
                 floor_mismatch_count=sum(r.get('floor_differs_from_operational',False) for r in results),
                 by_station={k:dict(v) for k,v in sorted(groups.items())})
    (path.parent/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
