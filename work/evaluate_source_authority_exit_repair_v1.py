from pathlib import Path
import sys,json,gzip,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.wu_source_authority_repair_v1 import repair
from core.exit_safe_sizing_repair_v1 import plan
from work.build_causal_weather_dataset_v1 import read_archive

root=Path.cwd();source=root/'outputs/taipei_2026-09-08_reheat_case/transition_audit';dest=Path(sys.argv[1]);assert not dest.exists();dest.mkdir(parents=True)
bundle_path=root/'outputs/source_delivery_calibration_2026-09-08/source_bundle.json.gz';bundle=json.load(gzip.open(bundle_path,'rt'))
rules=[]
for item in bundle['cases']:
 c=item['row']
 if c['station']!='RCSS':continue
 p=c['prediction'];role=p['source_role'];receipt=p['primary_rule_receipt']
 rules.append(dict(station=c['station'],local_date=c['local_date'],event_slug=p['event_slug'],received_at_utc=receipt['received_at_utc'],family=role['primary_source_family'],source_url=role['primary_source_url'],native_unit='C',receipt_sha256=receipt['sha256']))
policy=json.load(open('config/causal_weather_dataset_v1.json'));results=[];sizes=[]
for path in (source/'archives').glob('*.gz'):
 snapshot,receipt=read_archive(path,policy)
 for e in snapshot['events']:
  if e['icao']!='RCSS' or e['local_date']!='2026-09-08':continue
  at=snapshot['generated_at_utc'];past=[r for r in rules if r['received_at_utc']<=at];rule=max(past,key=lambda x:x['received_at_utc']) if past else None
  r=repair(e,rule,at);r['archive_sha256']=receipt['archive_sha256'];r['rule_evidence']=rule
  results.append(r)
  for q in e['market_ladder']:
   if q['bucket_label']=='32' and q['side']=='YES':
    v=plan(q['asks_top'],q['bids_top'],q['order_min_size'],.05,2.,visible_fraction=.25)
    sizes.append(dict(at=at,archive_sha256=receipt['archive_sha256'],fee_rate_status='sensitivity_assumption_not_per_snapshot_attested',plan=v))
results.sort(key=lambda x:x['decision_at_utc']);sizes.sort(key=lambda x:x['at'])
# Reproduce the exact recorded entry independently of the five-minute snapshots.
entry_path=source/'entry_inputs.json';raw_entry=json.loads(entry_path.read_text());entry={}
for sha,body in raw_entry.items():
 assert hashlib.sha256(body.encode()).hexdigest()==sha, 'raw_entry_hash'
 obj=json.loads(body);entry['book' if 'bids' in obj else 'metadata']=obj
b,m=entry['book'],entry['metadata']
assert b['market']==m['c'] and any(t['t']==b['asset_id'] and t['o']=='Yes' for t in m['t']), 'entry_identity'
exact_entry=dict(input_sha256=hashlib.sha256(entry_path.read_bytes()).hexdigest(),
 fee_rate=m['fd']['r'],fee_rate_status='recorded_entry_metadata',
 scenario_only=True,exchange_acceptance_proven=False,
 quote_clock_validation='see_original_transition_replay_not_a_new_live_quote',
 policy_1usd=plan(b['asks'],b['bids'],m['mos'],m['fd']['r'],2.),
 fee_minimum_isolation=plan(b['asks'],b['bids'],m['mos'],m['fd']['r'],2.,minimum_buy_usd=.1))
(dest/'exact_entry_sizing.json').write_text(json.dumps(exact_entry,indent=2)+'\n')
for name,rs in [('probabilities',results),('sizing',sizes)]:
 (dest/(name+'.json')).write_text(json.dumps(rs,indent=2)+'\n')
from collections import Counter
report=dict(source_status=dict(Counter(r['status'] for r in results)),source_reasons=dict(Counter(x for r in results for x in r['reasons'])),proof_status=dict(Counter(r['primary_proof_status'] for r in results)),sizing_status=dict(Counter(r['plan'].get('reason',r['plan']['status']) for r in sizes)),rows=len(results),positive_30_restored=sum(r['status']=='RESEARCH_ONLY' and any(x['bucket_label']=='30' and x['probability']>0 for x in r['probability_surface']['rows']) and any(x['bucket_label']=='30' and x['probability']==0 for x in r['legacy_surface']['rows']) for r in results),
 same_legacy_mean_sigma=True,probability_quality_validated=False,production_installed=False,orders_sent=False,
 sizing_scope='mathematical_depth_sensitivity_only; not quote-clock validation or entry approval',
 code_sha256={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ['core/wu_source_authority_repair_v1.py','core/exit_safe_sizing_repair_v1.py','core/free_paper_strategies_v2.py','core/atomic_probability_passport.py','work/evaluate_source_authority_exit_repair_v1.py']},input_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [bundle_path,source/'inventory.json']})
(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
