"""Offline diagnostic on settled tokens; never a calibration release.

Selected paper tokens are a biased subset. Repeated snapshots are aggregated
per token, not treated as independent days. No trade or production writes.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.remaining_source_boundary_v1 import evaluate_source_event


def score(data, settlements):
    positions = {}
    for p in settlements['positions']:
        receipt = p.get('settlement_receipt', {})
        if (receipt.get('status') == 'VERIFIED_FINAL'
                and receipt.get('token_id') == p.get('token_id')
                and receipt.get('event_slug') == p.get('event_slug')
                and receipt.get('condition_id') == p.get('condition_id')
                and receipt.get('token_payout') in (0, 1)):
            positions[(p['event_slug'], p['token_id'])] = p
    rows, excluded, seen = [], Counter(), set()
    for g in data['generations']:
        for x in g['events']:
            e = x['event']
            old = {r['bucket_label']: r for r in e['final_bucket_probabilities']['rows']}
            candidates = [q for q in e['market_ladder']
                          if (e['event_slug'], q['token_id']) in positions]
            if not candidates:
                excluded['NO_SETTLED_TOKEN_LABEL'] += 1
                continue
            variants = {s: evaluate_source_event(e, x['context'], x['source_receipt'],
                        as_of=g['at'], residual_std_c=s) for s in (0.5, 1., 1.5, 2., 3.)}
            if any(v['status'] != 'SHADOW_SENSITIVITY_ONLY' for v in variants.values()):
                excluded[variants[1.5].get('reason', 'UNAVAILABLE')] += 1
                continue
            for q in candidates:
                p = positions[(e['event_slug'], q['token_id'])]
                key = (g['at'], e['event_slug'], q['token_id'])
                if key in seen:
                    continue
                seen.add(key)
                if (q['condition_id'] != p['condition_id'] or q['side'] != p['side']
                        or e['local_date'] != p['local_date'] or e['icao'] != p['station']):
                    excluded['IDENTITY_MISMATCH'] += 1
                    continue
                # ISO timestamps here are UTC; compare parsed times explicitly.
                from datetime import datetime
                parse = lambda t: datetime.fromisoformat(t.replace('Z', '+00:00'))
                if parse(g['at']) >= parse(p['settlement_receipt']['closed_at_utc']):
                    excluded['POST_SETTLEMENT_SNAPSHOT'] += 1
                    continue
                field = 'yes_probability' if p['side'] == 'YES' else 'no_probability'
                label = q['bucket_label']
                probabilities = {'old': old[label][field]}
                for s, v in variants.items():
                    probabilities[str(s)] = next(r[field] for r in v['rows'] if r['bucket_label'] == label)
                y = p['settlement_receipt']['token_payout']
                rows.append(dict(at=g['at'], station=e['icao'], day=e['local_date'],
                                 token=q['token_id'], bucket=label, side=p['side'], target=y,
                                 probabilities=probabilities,
                                 brier={k: (v-y)**2 for k, v in probabilities.items()}))
    groups = defaultdict(list)
    for r in rows:
        groups[(r['station'], r['day'], r['token'])].append(r)
    summary = []
    for (st, day, token), rs in sorted(groups.items()):
        summary.append(dict(station=st, day=day, token=token, bucket=rs[0]['bucket'],
                            target=rs[0]['target'], snapshots=len(rs),
                            brier={k: sum(r['brier'][k] for r in rs)/len(rs)
                                   for k in rs[0]['brier']}))
    return dict(status='DIAGNOSTIC_ONLY', calibration_validated=False,
                decision_influence=False, independent_dates=sorted({r['day'] for r in rows}),
                exclusions=dict(excluded), groups=summary, rows=rows,
                limitations=['SELECTED_PAPER_TOKENS_ONLY', 'NO_HELD_OUT_DATES',
                             'NO_FULL_EVENT_OUTCOMES', 'RETROSPECTIVE_REPLAY_NOT_FORWARD_TEST'])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for k in ('input', 'settlements', 'output'):
        p.add_argument('--'+k, type=Path, required=True)
    a = p.parse_args()
    result = score(json.loads(a.input.read_text()), json.loads(a.settlements.read_text()))
    a.output.write_text(json.dumps(result, indent=2))
    print(json.dumps({k:v for k,v in result.items() if k != 'rows'}, indent=2))
