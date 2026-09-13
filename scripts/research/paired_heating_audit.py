"""Paired, hourly-thinned diagnostic audit. Never changes production weights."""
import json
from pathlib import Path
from collections import defaultdict
from statistics import mean
from datetime import datetime

ROOT = Path(__file__).resolve().parent
SCOPE = ['KAUS','HKO','LTFM','KSEA','LFPB','CYYZ','MMMX','FACT','ZGSZ','SBGR','LTAC']

def evaluate(rows):
    version = max(rows, key=lambda r:r['prediction']['cutoff'])['prediction']['calculation_id']
    paired = defaultdict(dict)
    for row in rows:
        p = row['prediction']
        if p['station'] not in SCOPE or p['calculation_id'] != version:
            continue
        for phase in ('checkpoint','remainder'):
            s = (row.get('score') or {}).get(phase,{})
            if s.get('status','').startswith('SCORED_'):
                paired[(p['station'],p['day'],p['cutoff'],phase)][p['model']] = (p,s)
    hourly = {}
    for key, models in sorted(paired.items()):
        if not all(m in models for m in ('gfs','icon')):
            continue
        a,b = models['gfs'],models['icon']
        if a[0]['observation'] != b[0]['observation']:
            continue
        phase=key[3]
        target='actual_c' if phase=='checkpoint' else 'actual_gain_c'
        field='predicted_c' if phase=='checkpoint' else 'predicted_gain_c'
        if a[1][target] != b[1][target]:
            raise ValueError('PAIRED_TARGET_MISMATCH')
        # First valid paired control per UTC hour; not a vote for every poll.
        h=(key[0],key[1],datetime.fromisoformat(key[2]).replace(minute=0,second=0,microsecond=0).isoformat(),phase)
        y=a[1][target]
        hourly.setdefault(h,dict(station=key[0],day=key[1],cutoff=key[2],phase=phase,
            gfs_error=abs(a[1][field]-y),icon_error=abs(b[1][field]-y),
            equal_mix_error=abs((a[1][field]+b[1][field])/2-y),
            persistence_error=a[1]['baseline_absolute_error_c']))
    result=[]
    for st in SCOPE:
        for phase in ('checkpoint','remainder'):
            rr=[r for r in hourly.values() if r['station']==st and r['phase']==phase]
            days=sorted({r['day'] for r in rr})
            metrics={}
            for name in ('gfs_error','icon_error','equal_mix_error','persistence_error'):
                metrics[name]=mean(mean(r[name] for r in rr if r['day']==d) for d in days) if days else None
            result.append(dict(station=st,phase=phase,days=days,hourly_controls=len(rr),**metrics))
    return dict(version=version,calibration_fitted=False,decision_influence=False,
        target='SAMPLED_WEATHER_NOT_SETTLEMENT',metrics=result,controls=list(hourly.values()))

if __name__=='__main__':
    rows=json.loads((ROOT/'predictions.json').read_text())
    out=evaluate(rows)
    (ROOT/'paired_audit.json').write_text(json.dumps(out,indent=2))
    lines=['# Проверка пригодности к калибровке','',
        'Одна версия расчёта; GFS и ICON на одинаковых моментах и наблюдениях. Первый доступный парный пример за час; дни имеют равный вес. Это сравнение погодных диагностик с неизменной текущей температурой, не старой торговой вероятности с новой.',
        '', '| Станция | Цель | Дней | Часов | GFS MAE °C | ICON | Среднее двух | Без прогрева |',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for r in out['metrics']:
        vals=[f'{r[k]:.3f}' if r[k] is not None else '—' for k in ('gfs_error','icon_error','equal_mix_error','persistence_error')]
        lines.append('| '+ ' | '.join([r['station'],r['phase'],str(len(r['days'])),str(r['hourly_controls'])]+vals)+' |')
    lines += ['', 'Калибровка не обучена: для остатка суток есть максимум один завершённый день на станцию. Разделить его на независимые обучающие и проверочные дни нельзя. Пропуски остаются пропусками; HKO здесь только наблюдения, не Daily Extract и не основание допуска.',
        '', 'Следующий шаг: искать совместимые более ранние причинные входы и финальные метки в существующей обучающей цепочке. При их отсутствии накопить следующие дни в уже работающем журнале. Числа этой таблицы не доказывают улучшение финальных вероятностей или прибыльность.']
    (ROOT/'REPORT.md').write_text('\n'.join(lines)+'\n')
