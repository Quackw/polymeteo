"""Per-city evidence inventory; never converts pooled training loss into admission."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


def build(artifact,examples,source,scope):
    if fingerprint({k:v for k,v in artifact.items() if k!='artifact_sha256'})!=artifact['artifact_sha256']:
        raise ValueError('ARTIFACT_CHANGED')
    for e in examples:
        if fingerprint({k:v for k,v in e.items() if k!='example_sha256'})!=e['example_sha256']:
            raise ValueError('EXAMPLE_CHANGED')
    if len({e['case_id'] for e in examples})!=len(examples):raise ValueError('DUPLICATE_CASE')
    if len(examples)!=artifact['data_audit']['training_cases']:raise ValueError('EXAMPLE_COUNT_MISMATCH')
    if source['identity']!=artifact['inputs']['source_identity'] or source['generated_at_utc']!=artifact['inputs']['source_report_at_utc']:
        raise ValueError('SOURCE_REPORT_MISMATCH')
    rows=[]
    for station in scope['active_stations']:
        selected=[e for e in examples if e['station']==station]
        dates=sorted({e['local_date'] for e in selected})
        paired=[p for p in source['scoreboard']['paired_metrics'] if p['scope']=='station:'+station
            and p['left']=='decayed_current_bias' and p['right']=='observed_max_plus_remaining']
        groups=sorted({e['group'] for e in selected})
        group_support=[g for g in artifact['fit']['groups'] if g['group'] in groups]
        blockers=[]
        if not dates:blockers.append('NO_COMPATIBLE_TRAINING_EXAMPLES')
        if station=='HKO':blockers.append('HKO_EXCLUDED_BY_CURRENT_CALIBRATOR')
        if not group_support or any(g['status']!='TRAINING_FIT_UNVALIDATED' for g in group_support):
            blockers.append('POOLED_TRAINING_SUPPORT_INSUFFICIENT')
        blockers.extend(['LATER_DAY_CALIBRATED_VALIDATION_MISSING','HEATING_AND_PEAK_TARGETS_NOT_IN_THIS_TABLE',
                         'ATOMIC_YES_NO_FORMULA_COMPATIBILITY_UNPROVEN'])
        rows.append(dict(station=station,training_cases=len(selected),distinct_dates=len(dates),dates=dates,
            groups=groups,group_support=[dict(group=g['group'],status=g['status'],support=g['support']) for g in group_support],
            descriptive_paired_probability_comparison=paired,blockers=blockers,paper_admission_allowed=False))
    return dict(schema_version='ten_city_calibration_readiness_v1',source_at_utc=source['generated_at_utc'],
        artifact_sha256=artifact['artifact_sha256'],active_training_cases=sum(r['training_cases'] for r in rows),
        all_training_cases=len(examples),rows=rows,weights_deployed=False,profit_verified=False,
        comparison_target='final_market_bucket_not_exact_temperature_or_peak',
        heldout_validation_status='NOT_PERFORMED_NO_FITTED_GROUP',
        note='Paired baseline results are descriptive original forecasts, not validation of fitted corrections.')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);p.add_argument('--scope',type=Path,required=True)
    a=p.parse_args();root=a.directory
    artifact=json.loads((root/'artifact.json').read_text());source=json.loads((root/'source_report.json').read_text())
    if hashlib.sha256((root/'source_report.json').read_bytes()).hexdigest()!=artifact['inputs']['source_report_sha256']:
        raise ValueError('SOURCE_BYTES_CHANGED')
    examples=[json.loads(l) for l in (root/'training_examples.jsonl').read_text().splitlines()]
    r=build(artifact,examples,source,json.loads(a.scope.read_text()))
    (root/'ten_city_readiness.json').write_text(json.dumps(r,indent=2)+'\n')
    lines=['# Калибровка десяти городов', '', '| Станция | Примеров | Дней | Период |', '|---|---:|---:|---|']
    for row in r['rows']:
        dates=row['dates'];period=(dates[0]+' — '+dates[-1]) if dates else 'нет'
        lines.append(f"| {row['station']} | {row['training_cases']} | {row['distinct_dates']} | {period} |")
    lines+=['','Допуск не выдан ни одному городу. Сравнение вероятностей ниже — описательное, не проверка обученной поправки.',
            'Гонконг исключён текущим калибратором. Таблица не содержит точных целей оставшегося прогрева и времени пика.',
            'Совместимость с формулой нового атомарного YES/NO-контура не подтверждена.','',
            '| Станция | Δ Brier: поправка текущей температуры минус максимум + оставшийся прогноз | Дней сравнения |',
            '|---|---:|---:|']
    for row in r['rows']:
        for c in row['descriptive_paired_probability_comparison']:
            lines.append(f"| {row['station']} | {c['multiclass_brier']:+.5f} | {c['dates']} |")
    lines+=['','Отрицательная разница лучше для поправки текущей температуры. Малое число дней не доказывает устойчивое преимущество.']
    (root/'REPORT.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:v for k,v in r.items() if k!='rows'}))
