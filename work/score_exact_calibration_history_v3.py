"""Read-only causal join of locally retained forecasts, rules and weather outcomes."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from work.exact_boundary_source_archive_v2 import load_receipt
from core.exact_final_distribution_score_v3 import score,clock


def build(root):
    root=Path(root);state=json.loads((root/'state.json').read_text())
    rules=defaultdict(list);outcomes=defaultdict(list);seen=set();forecasts=[];excluded=Counter()
    for cycle in state['cycles']:
        for kind,source in cycle['sources'].items():
            sha=source['source_receipt']['source_sha256']
            if (kind,sha) in seen:
                continue
            seen.add((kind,sha))
            receipt,raw=load_receipt(root/'primary_archive',sha)
            available=receipt['persisted_at_utc'];payload=json.loads(raw)
            if kind=='forecast':
                if not source.get('fresh_post_activation_generation'):
                    excluded['REFERENCE_OR_STALE_FORECAST_SNAPSHOT']+=1
                    continue
                forecasts.append((clock(available),sha,payload))
            elif kind=='rules':
                for row in payload['rows']:
                    rules[row.get('event_slug')].append((clock(available),sha,row))
            elif kind=='closeouts':
                for row in payload['passports'].values():
                    outcomes[(row.get('station'),row.get('market_date'))].append((clock(available),sha,row))
    rows=[];hour_samples=set()
    for available,sha,forecast in sorted(forecasts,key=lambda x:x[0]):
        generated=clock(forecast.get('generated_at_utc'))
        for event in forecast['events']:
            slug=event.get('event_slug')
            candidates=[r for r in rules.get(slug,[]) if clock(r[2].get('contract_fetched_at_utc')) and clock(r[2]['contract_fetched_at_utc'])<=r[0]]
            # Earliest acquisition that permits a causal join, never choose by outcome.
            candidates.sort(key=lambda r:max(available,r[0]))
            if not candidates:
                excluded['RULES_NOT_RETAINED']+=1;continue
            rule_at,rule_sha,contract=candidates[0];decision=max(available,rule_at)
            if not generated or (decision-generated).total_seconds()>600:
                excluded['FORECAST_STALE_AT_RULE_JOIN']+=1;continue
            try:
                local=decision.astimezone(ZoneInfo(contract.get('configured_timezone')))
            except (TypeError,ValueError,ZoneInfoNotFoundError):
                excluded['TIMEZONE_UNPROVEN']+=1;continue
            if event.get('local_date','') < local.date().isoformat():
                excluded['PAST_MARKET_DAY_AT_CAPTURE']+=1;continue
            key=(event.get('icao'),event.get('local_date'),local.strftime('%Y-%m-%dT%H'))
            if key in hour_samples:
                continue
            hour_samples.add(key)
            row=dict(station=key[0],market_date=key[1],decision_local=local.isoformat(),
                forecast_source_sha256=sha,rules_source_sha256=rule_sha,decision_at_utc=decision.isoformat(),
                status='PENDING_OFFICIAL_WEATHER',entry_authorized=False,
                exact_next_target_present=bool((event.get('ladder_roles') or {}).get('higher_step_1_yes',{}).get('token_id')),
                conditioning_floor_present=(event.get('probability_surface') or {}).get('conditioning_floor_c') is not None)
            matches=[]
            for received,outcome_sha,passport in sorted(outcomes[(key[0],key[1])],key=lambda r:r[0]):
                if passport.get('status')!='PROVEN' or passport.get('source_finalized') is not True:
                    continue
                result=score(event,contract,passport,decision_at_utc=decision.isoformat(),outcome_received_at_utc=received.isoformat())
                matches.append((outcome_sha,result))
            valid=[(h,r) for h,r in matches if r['status']=='SCORED_DERIVED_WEATHER']
            finals={r['official_final_c'] for _,r in valid}
            if len(finals)>1:
                row.update(status='CONFLICTING_FINAL_VALUES',reasons=['RETAINED_FINAL_REVISIONS_CONFLICT'])
            elif valid:
                outcome_sha,result=valid[0];row.update(result,official_source_sha256=outcome_sha)
            elif matches:
                row.update(matches[0][1],official_source_sha256=matches[0][0])
            rows.append(row)
    scored=[r for r in rows if r['status']=='SCORED_DERIVED_WEATHER']
    return dict(created_at_utc=datetime.now(timezone.utc).isoformat(),dataset_id=state['dataset_id'],
        activation_boundary_utc=state['activation_boundary_utc'],collection_cycles=len(state['cycles']),
        status_counts=dict(Counter(r['status'] for r in rows)),exclusions=dict(excluded),rows=rows,
        exact_next_target_observations=sum(r['exact_next_target_present'] for r in rows),
        scored_hour_observations=len(scored),scored_station_days=len({(r['station'],r['market_date']) for r in scored}),
        entry_authorized=False,profit_proven=False,
        scope='One first available forecast per station/market-day/local-hour; hours are dependent observations. Derived weather scoring is not PnL or primary-payload verification.')


if __name__=='__main__':
    root=ROOT/'outputs/exact_calibration_history_v3_current'
    result=build(root)
    (root/'scoring_latest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))
