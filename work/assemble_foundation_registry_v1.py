#!/usr/bin/env python3
"""Join frozen inventories into a reusable research map, without executing models."""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
import hashlib
import gzip
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)+'\n')


def row_keys(path):
    result = {}
    tree = ast.parse(path.read_bytes())
    for node in ast.walk(tree):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == 'row' for t in targets) and isinstance(node.value, ast.Dict):
            for key in node.value.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    result[key.value] = key.lineno
    return result


def role(name):
    # Conservative review classes, not an automatic training allowlist.
    if (re.search(r'(^truth_|^official_final_|^outcome_|^label_|pnl|_error|bucket_hit|contract_hit|^profit|^return_)', name)
            or name in {'daily_tmax','daily_tmin','tmax_time_local','tmin_time_local','exact_bucket_hit'}):
        return 'LABEL_OR_RESULT_NEVER_DIRECT_FEATURE'
    if re.search(r'(token|condition|station|icao|city|timezone|local_date|date_local|timestamp|_time|_at_utc|_age|_key|schema|source|quality|trust|conflict|safety|resolution|status|loaded)', name):
        return 'IDENTITY_CLOCK_OR_QUALITY_CONTEXT'
    if re.search(r'(market_|best_bid|best_ask|spread|depth|fee|slippage|edge_|decision|order_|cash|shares)', name):
        return 'MARKET_OR_DECISION_CONTEXT'
    if re.search(r'(forecast_|probabil|confidence|model_avg|model_high|model_low)', name):
        return 'MODEL_OUTPUT_OR_PRIOR_CANDIDATE'
    return 'WEATHER_OR_CONTEXT_CANDIDATE'


def group(name):
    groups = [
        ('targets', r'(^truth_|^official_final_|^outcome_|^label_|pnl|_error|bucket_hit|contract_hit|daily_tmax|daily_tmin)'),
        ('cloud_radiation_precipitation', r'(cloud|ceiling|visibility|solar|radiation|precip|haze|clear|rain|thunder|fog|mist)'),
        ('wind', r'wind|gust'), ('moisture', r'dew|humid|moisture'), ('pressure', r'pressure|slp|altimeter'),
        ('heating_peak_remaining_gain', r'(heat|cool|peak|flatten|plateau|reheat|reversal|remaining|temp_rise|temp_trend|recent_high|last_high)'),
        ('market_execution', r'(market|bid|ask|spread|depth|fee|edge|decision|shares|order|cash)'),
        ('forecast_models', r'(forecast|model|probab|ensemble|bias|confidence)'),
        ('identity_time_quality', r'(source|quality|trust|conflict|time|date|icao|station|schema|key|status|loaded|count)'),
        ('season_climate', r'(season|month|day_of_year|sunrise|sunset|daylength|prev_day|clim)'),
        ('temperature', r'temp|max|tmin|tmax|bucket'),
    ]
    return next((k for k, pattern in groups if re.search(pattern,name,re.I)), 'other_context')


def build(root, output):
    root, output = root.resolve(), output.resolve()
    inventories = [read(p) for p in sorted(output.glob('*_inventory.json')) if p.name != 'history_inventory.json']
    inventories = [x for x in inventories if x.get('schema_version') == 'polymeteo_foundation_inventory_v1']
    by_label = {x['label']: x for x in inventories}
    local = by_label['local']
    # One content identity per path/version, with all observed locations retained.
    modules = {}
    for inv in inventories:
        for item in inv['source_modules']:
            key = (item['path'],item['sha256'])
            record = modules.setdefault(key, dict(item, locations=[]))
            record['locations'].append({'label':inv['label'],'root':inv['root']})
    fields = defaultdict(list)
    variables = defaultdict(list)
    for (path, sha), m in modules.items():
        ref = {'path':path,'sha256':sha,'locations':[x['label'] for x in m['locations']],
               'test_only':path.startswith('tests/')}
        for name, lines in m['field_references'].items():
            fields[name].append(dict(ref, lines=lines))
        for name, line in m['python_variables'].items():
            variables[name].append(dict(ref, line=line))
    with gzip.open(output/'all_variable_references.jsonl.gz', 'wt', encoding='utf-8') as f:
        for name in sorted(set(fields)|set(variables)):
            f.write(json.dumps({'name':name,'field_references':fields.get(name,[]),
                                'python_variable_references':variables.get(name,[]),
                                'interpretation':'static occurrences; not automatically a model feature or deployed consumer'},
                               ensure_ascii=False,separators=(',',':'))+'\n')

    features = {}
    def add(name, namespace, origin, *, kind=None):
        key = namespace+':'+name
        item = features.setdefault(key, {'name':name,'namespace':namespace,'role':kind or role(name),
                                         'family':group(name),'origins':[],
                                         'training_eligible':False,
                                         'eligibility_reason':'Requires explicit target, units, causal availability and held-out validation'})
        if origin not in item['origins']:
            item['origins'].append(origin)
    ltac = read(root/'models/metadata/feature_schema.json')
    for checkpoint, names in ltac['feature_tables'].items():
        for name in names:
            add(name,'ltac_checkpoint',{'path':'models/metadata/feature_schema.json','pointer':'/feature_tables/'+checkpoint})
    for name in ltac['observations_schema']:
        add(name,'ltac_observations',{'path':'models/metadata/feature_schema.json','pointer':'/observations_schema'})
    for name in ltac['daily_targets_schema']:
        add(name,'ltac_daily_targets',{'path':'models/metadata/feature_schema.json','pointer':'/daily_targets_schema'},kind='LABEL_OR_DAY_COMPLETENESS_NOT_INTRADAY_INPUT')
    rolling=read(root/'models/metadata/intraday_rolling_schema.json')
    for name in rolling['rolling_features']:
        add(name,'ltac_rolling',{'path':'models/metadata/intraday_rolling_schema.json','pointer':'/rolling_features'})
    for namespace,path in [('weather_core_logger','scripts/weather_core_feature_logger.py'),('qrf_logger','scripts/qrf_feature_logger.py')]:
        for name, line in row_keys(root/path).items():
            add(name,namespace,{'path':path,'line':line})
    recovered=output/'recovered/server68'
    transition=read(recovered/'config/transition_trading_v2_shadow_model_registry_v1.json')
    for model in transition['models']:
        for name in model['features']:
            add(name,'transition_pnext',{'path':str((recovered/'config/transition_trading_v2_shadow_model_registry_v1.json').relative_to(root)),
                                        'model_version':model['model_version']})
    for module in ['core/free_market_model_v2.py','core/remaining_gain_probability_v1.py',
                   'core/fast_causal_heating_v1.py','core/peak_timing_advisory.py','core/official_peak_profile.py',
                   'core/exact_boundary_final_probability_v2.py']:
        candidates=[m for m in modules.values() if m['path']==module]
        # Keep each content version's references; never overwrite newer server source with local.
        for m in candidates:
            for name,lines in m['field_references'].items():
                if re.search(r'^(remaining_|peak_|thermal_|heating_|cooling_|cloud_|wind_|pressure_|solar_|radiation_|boundary_|observed_|physical_|trend_|temperature_|forecast_|probabil|p_|official_temp)', name):
                    add(name,'physics_and_probability',{'path':module,'sha256':m['sha256'],'line':lines[0],
                                                       'locations':[x['label'] for x in m['locations']]})
    # Minimal causal/execution contract, with references where available.
    for name in ['station','local_date','condition_id','token_id','side','market_unit','bucket_interval_c',
                 'observed_at_utc','received_at_utc','known_at_utc','decision_at_utc','label_known_at_utc',
                 'capture_generation_id','book_timestamp','best_bid','best_ask','asks_top','bids_top',
                 'order_min_size','min_tick','fee_rate','entry_fee_usd','exit_fee_usd','shares','depth',
                 'source_conflict_flags','source_quality_status','model_identity','training_cutoff_utc']:
        if name in fields:
            add(name,'causal_market_contract',{'static_references_in':'all_variable_references.jsonl.gz'})
    dictionary = {'scope':'curated declared features and important contexts; full static name index is separate',
                  'classifier':'name-based conservative review labels, not an automatic training allowlist',
                  'features':sorted(features.values(),key=lambda x:(x['namespace'],x['name']))}
    save(output/'feature_dictionary.json',dictionary)

    dataset_groups=[]
    for inv in inventories:
        groups=defaultdict(lambda:{'file_count':0,'logical_bytes':0,'extensions':Counter(),'examples':[]})
        for f in inv['files']:
            if f['kind']!='file': continue
            parts=f['path'].split('/')
            if parts[0] in SOURCE_ONLY: continue
            key='/'.join(parts[:2]) if len(parts)>2 else parts[0]
            g=groups[key];g['file_count']+=1;g['logical_bytes']+=f['bytes'];g['extensions'][f['suffix']]+=1
            if len(g['examples'])<5:g['examples'].append(f['path'])
        for path,g in groups.items():
            dataset_groups.append(dict(label=inv['label'],root=inv['root'],path=path,**g,
                                       coverage='file inventory only; copies, archives and snapshots are not independent observations'))
    save(output/'dataset_catalog.json',dataset_groups)

    cases=defaultdict(list)
    for label,path in [('local',root/'docs/control_cases/market_screenshot_cases.json'),('server68',recovered/'docs/control_cases/market_screenshot_cases.json')]:
        for row in read(path)['cases']:
            cases[row['id']].append({'location':label,'record':row,
                                    'record_sha256':hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()})
    save(output/'control_cases_union.json',{'merge_policy':'keep all versions per ID; never auto-resolve disagreements',
                                          'unique_case_ids':len(cases),'cases':dict(cases)})

    manifests={}
    for name in ['runtime_code_identity_manifest.json','runtime_canonical_entrypoints_manifest.json']:
        manifests[name]=read(recovered/'config'/name)
    registered={r['path']:r.get('sha256') for r in manifests['runtime_code_identity_manifest.json']['entries']}
    source_map=[]
    services=read(output/'server68_service_map.json')['services']
    for (path,sha),m in sorted(modules.items()):
        entry_services=[{'id':s['Id'],'state':s.get('ActiveState'),'last_result':s.get('Result'),
                         'last_exit':s.get('ExecMainExitTimestamp')} for s in services
                        if any(p.endswith('/'+path) for p in s['observed_entry_paths'])]
        source_map.append({'path':path,'sha256':sha,'locations':m['locations'],'imports':m['imports'],
                           'registered_server68_sha256':registered.get(path),
                           'server68_registered_content_match':registered.get(path)==sha,
                           'direct_entry_services':entry_services,
                           'meaning':'static import and configured entry mapping; indirect/dynamic execution and economic usefulness are not proven'})
    save(output/'module_registry.json',source_map)
    history=read(output/'history_inventory.json')
    counts=Counter(x['namespace'] for x in features.values())
    report={'inventory_count':len(inventories),'located_file_records':sum(x['summary']['files'] for x in inventories),
            'logical_bytes_with_copies':sum(x['summary']['bytes'] for x in inventories),
            'path_content_source_versions':len(modules),'static_field_names':len(fields),
            'python_variable_names':len(variables),'all_symbol_names':len(set(fields)|set(variables)),
            'curated_feature_context_records':len(features),'curated_unique_names':len({x['name'] for x in features.values()}),
            'feature_namespaces':dict(counts),'control_case_ids':len(cases),
            'case_ids_with_different_versions':sum(len({r['record_sha256'] for r in rows})>1 for rows in cases.values()),
            'commits':len(history['commits']),'local_git_refs':len(history['refs']),
            'history_first_date':min(x['at'] for x in history['commits']),
            'history_last_date':max(x['at'] for x in history['commits']),
            'truncated_inventories':[x['label'] for x in inventories if x['truncated']],
            'parse_errors':{x['label']:x['errors'] for x in inventories if x['errors']},
            'safety':{'runtime_changed':False,'orders_sent':0,'secrets_exported_in_indexes':False,
                      'checkpoint_deserialization':False,'training_or_profitability_claim':False}}
    save(output/'foundation_summary.json',report)
    lines=['# Словарь признаков и контекста POLYMETEO','',
           'Это реестр кандидатов, меток и служебного контекста. Наличие в словаре не разрешает обучение.',
           'Поля результата отделены от входов. Одно имя в разных контурах сохраняет отдельное происхождение.',
           'Категории по имени — подсказка для проверки; это не автоматический список допустимых входов.','',
           '| Контур | Полей |','|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in sorted(counts.items())]
    for namespace in sorted(counts):
        lines += ['',f'## {namespace}','','| Имя | Роль | Группа |','|---|---|---|']
        lines += [f"| `{x['name']}` | {x['role']} | {x['family']} |" for x in dictionary['features'] if x['namespace']==namespace]
    (output/'FEATURE_DICTIONARY.md').write_text('\n'.join(lines)+'\n')
    return report


SOURCE_ONLY={'core','forecast','scripts','work','tests','deploy','gates','market','trading',
             'monitoring','evidence','analysis','legacy','ops','compatibility','sources','regional_model_lab'}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--inventory',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(build(args.root,args.inventory),ensure_ascii=False))
