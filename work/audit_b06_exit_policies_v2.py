"""Separate retrospective exit-policy comparison; never creates paper orders."""
import argparse
import json
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from work.capture_temperature_ladder_books import simulate_sell_to_bids
from work.build_weather_strategy_arbiter import taker_fee


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def evaluate(cases, snapshots):
    selected = {}
    for row in sorted(cases, key=lambda r: (r['opened_at_utc'], r['candidate_key'])):
        key = (row['date'], row['station'], row['token_id'], row['side'])
        selected.setdefault(key, row)
    policies = {}
    for minutes in (None, 10, 20, 30, 60):
        rows = []
        for case in selected.values():
            opened = stamp(case['opened_at_utc'])
            shares = case['entry_fill']['shares']
            entry_cash = case['entry_total_cash_usd']
            result = dict(candidate_key=case['candidate_key'], station=case['station'],
                          bucket=case['bucket'], entry_cash_usd=entry_cash,
                          status='UNRESOLVED', realized_pnl_usd=None, deadline_seen_without_depth=False)
            last = None
            for book in snapshots.get(case['token_id'], []):
                age = (stamp(book['captured_at_utc']) - opened).total_seconds()
                if age <= 0 or book.get('fetch_status') != 'ok':
                    continue
                fill = simulate_sell_to_bids(book.get('bids_top') or [], shares)
                deadline = minutes is not None and age >= minutes * 60
                if not fill.get('fully_filled'):
                    if deadline:
                        result['deadline_seen_without_depth'] = True
                    continue
                pnl = fill['proceeds_usd'] - taker_fee(shares, fill['avg_price']) - entry_cash
                last = dict(pnl_usd=pnl, at_utc=book['captured_at_utc'])
                if pnl >= case.get('stake_usd', 1.0) * 0.25 or deadline:
                    result.update(status='REPLAY_EXIT', realized_pnl_usd=pnl,
                                  exit_at_utc=book['captured_at_utc'], elapsed_minutes=age / 60,
                                  reason='TP25' if pnl >= case.get('stake_usd', 1.0) * 0.25 else 'TIME_EXIT')
                    break
            result['last_historical_mark'] = last
            rows.append(result)
        closed = [r for r in rows if r['realized_pnl_usd'] is not None]
        values = [r['realized_pnl_usd'] for r in closed]
        policies['TP25_ONLY' if minutes is None else f'TP25_OR_{minutes}MIN'] = dict(
            cases=len(rows), closed=len(closed), unresolved=len(rows)-len(closed),
            realized_pnl_usd=sum(values),
            realized_without_best_usd=sum(values)-max(values) if values else None,
            complete_cohort_pnl_usd=sum(values) if len(closed)==len(rows) else None, rows=rows)
    return dict(schema_version='b06_exit_policy_audit_v2', mode='RETROSPECTIVE_RESEARCH',
                paper_positions_created=False, calibration_validated=False,
                policies=policies, limitations=[
                    'Recorded snapshots only; missing intervals cannot prove an executable exit.',
                    'Fees use existing scenario function, not verified per-market fee receipts.',
                    'One earliest entry per date/station/token/side; alternatives never summed.',
                    'Parameter selection on these same cases is not validation.'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--books', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    snapshots = {}
    with args.books.open() as source:
        for line in source:
            row = json.loads(line)
            if row.get('token_id') and row.get('captured_at_utc'):
                snapshots.setdefault(row['token_id'], []).append(row)
    for rows in snapshots.values():
        rows.sort(key=lambda r: r['captured_at_utc'])
    result = evaluate(json.loads(args.cases.read_text())['rows'], snapshots)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: {a:b for a,b in v.items() if a!='rows'} for k,v in result['policies'].items()}, indent=2))


if __name__ == '__main__':
    main()
