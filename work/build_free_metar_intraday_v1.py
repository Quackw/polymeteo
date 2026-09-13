#!/usr/bin/env python3
"""Make an immutable intraday experiment from exact, already received inputs.

No network or account access. A prospective build uses the real current clock;
an explicit historical clock is confined to clearly identified offline replay.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_metar_intraday_v1 import predict,prepare
from core.free_metar_observations_v1 import decode,require
from core.free_market_model_v2 import fingerprint
from core.native_intraday_inputs_v1 import current_events

CODE=('core/free_metar_intraday_v1.py','core/free_metar_observations_v1.py','core/native_intraday_inputs_v1.py',
    'core/causal_weather_cases_v1.py','core/free_forecast_pair_v1.py','core/free_market_model_v2.py',
    'core/active_station_scope_v1.py','core/free_paper_strategies_v2.py','core/weather_primary_rule_v3.py',
    'work/build_free_metar_intraday_v1.py')


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()


def bounded(path,limit):
    require(path.stat().st_size<=limit,'input_size_limit:'+path.name)
    with path.open('rb') as f:raw=f.read(limit+1)
    require(len(raw)<=limit,'input_size_limit:'+path.name);return raw


def run(inputs,output,as_of=None):
    output.mkdir(parents=True,exist_ok=False)
    policy_raw=bounded(ROOT/'config/free_metar_intraday_v1.json',100000);p=json.loads(policy_raw)
    code={name:sha((ROOT/name).read_bytes()) for name in CODE}
    identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw)))
    raw={name:bounded(inputs/(name+'.json'),16000000) for name in ['native','passport','pair','plan','rules','metar_entries']}
    entries=json.loads(raw['metar_entries']);require(isinstance(entries,list) and len(entries)<=32,'metar_input_entry_limit')
    metar_inputs={}
    for entry in entries:
        name=entry['file'];require(re.fullmatch(r'metar_[0-9]{3}\.json',name) is not None,'metar_input_path')
        metar_inputs[name]=bounded(inputs/name,2000000)
    cutoff=as_of or datetime.now(timezone.utc).isoformat()
    mode='offline_replay' if as_of is not None else 'prospective_local_shadow'
    prepared=prepare(raw['native'],raw['passport'],raw['pair'],raw['plan'],p,cutoff)
    products={};source_errors={};source_summary=[]
    for entry in entries:
        try:
            product=decode(metar_inputs[entry['file']],entry['receipt'],prepared['stations'],cutoff,entry['station_ids'],entry['hours'])
            source_summary.append(dict(file=entry['file'],source_rows=product['source_rows'],accepted_rows=len(product['records']),
                rejected=product['rejected'],missing_stations=product['missing_stations']))
            for station in entry['station_ids']:
                require(station not in products,'metar_multiple_products_for_station');products[station]=product
        except (KeyError,ValueError,TypeError) as exc:source_errors[entry['file']]=str(exc)
    rules=json.loads(raw['rules']);rows=[];unavailable=[]
    for event in current_events(prepared['native'],cutoff):
        try:
            require(event['station'] in products,'free_metar_product_missing')
            require(event['event_slug'] in rules,'market_rule_not_yet_recorded')
            result=predict(prepared,event,products[event['station']],rules[event['event_slug']],p,cutoff)
            result.update(model_identity=identity,policy_sha256=sha(policy_raw))
            result['id']=fingerprint([identity,result['station'],result['local_date'],result['event_slug'],cutoff,
                result['capture_generation_id'],result['observation']['source_response_sha256'],result['primary_rule_receipt']['sha256']])
            rows.append(result)
        except (KeyError,ValueError,TypeError) as exc:unavailable.append(dict(station=event['station'],local_date=event['local_date'],event_slug=event['event_slug'],reason=str(exc)))
    (output/'predictions.jsonl').write_bytes(b''.join(encoded(r)+b'\n' for r in rows))
    (output/'policy.json').write_bytes(policy_raw)
    report=dict(schema_version='free_metar_intraday_build_v1',model_identity=identity,evaluation_mode=mode,
        decision_at_utc=cutoff,completed_at_utc=datetime.now(timezone.utc).isoformat(),code_identity=code,policy_sha256=sha(policy_raw),
        input_directory=str(inputs.resolve()),input_sha256={name+'.json':sha(body) for name,body in raw.items()},
        metar_input_sha256={name:sha(body) for name,body in metar_inputs.items()},
        current_day_events=len(rows)+len(unavailable),predicted_events=len(rows),unavailable=unavailable,
        source_summary=source_summary,source_errors=source_errors,
        native_full_day_unavailable_among_predictions=sum(r['native_full_day_status']!='forecast_probability_available' for r in rows),
        variant_counts=dict(Counter(v for r in rows for v in r['distributions'])),
        primary_source_counts=dict(Counter(r['source_role']['primary_source_family'] for r in rows)),
        predictions_sha256=sha((output/'predictions.jsonl').read_bytes()),
        shadow_only=True,decision_influence=False,actual_orders_sent=False,paid_api_used=False,profit_verified=False,
        limitations=['uncalibrated_candidate_no_skill_claim','METAR_is_not_exact_market_settlement',
            'partial_day_sampling_does_not_prove_continuous_maximum','saved_baselines_have_their_own_earlier_generation_clock',
            'no_book_execution_or_PnL_in_this_builder','historical_replay_never_claims_prospective_prediction'])
    (output/'report.json').write_bytes(encoded(report)+b'\n');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--inputs',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--as-of');args=parser.parse_args();report=run(args.inputs,args.output,args.as_of)
    print(json.dumps({k:report[k] for k in ['model_identity','evaluation_mode','decision_at_utc','current_day_events','predicted_events',
        'native_full_day_unavailable_among_predictions','variant_counts','primary_source_counts','unavailable','source_errors']},indent=2))
