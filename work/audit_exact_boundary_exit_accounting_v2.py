"""Read-only historical reconciliation; never rewrites source strategy state."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path


def clock(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result if result.tzinfo else None
    except ValueError:
        return None


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def reconcile(state, as_of):
    """Separate valid exits, official fallback and unresolved historical evidence."""
    if clock(as_of) is None:
        raise ValueError('timezone-aware as_of required')
    rows = []
    for oid, opportunity in sorted(state['opportunities'].items()):
        policy = opportunity['execution_policies']['EXACT_BOUNDARY_ADAPTIVE']
        hold = policy['exit_lanes']['HOLD_OFFICIAL']
        entered = clock(policy.get('entered_at_utc'))
        settled = clock(hold.get('closed_at_utc'))
        shares, cost = policy.get('shares'), policy.get('entry_total_cost_usd')
        payout = hold.get('official_token_payout')
        official = (hold.get('status') == 'CLOSED_OFFICIAL'
                    and hold.get('settlement_identity') == 'EXACT_TARGET_TOKEN'
                    and finite(payout) and payout in (0, 1)
                    and finite(shares) and shares > 0 and finite(cost) and cost > 0
                    and entered is not None and settled is not None
                    and entered <= settled <= clock(as_of))
        hold_pnl = shares * payout - cost if official else None
        for name in ('TP25', 'TP50', 'TP90'):
            tp = policy['exit_lanes'].get(name, {})
            reason = []
            recorded_tp = tp.get('status') == 'CLOSED_TP_DEPTH_PROVEN'
            tp_pnl = None
            if recorded_tp:
                fill = tp.get('exit_fill', {})
                quote = clock(fill.get('quote_captured_at_utc'))
                reached = clock(opportunity.get('target_reached_at_utc'))
                closed = clock(tp.get('closed_at_utc'))
                if not (entered and reached and quote and closed
                        and entered <= reached <= quote <= closed <= clock(as_of)
                        and (not settled or closed <= settled)):
                    reason.append('TP_CAUSAL_TIME_UNPROVEN')
                if not (fill.get('book_hash') and finite(fill.get('shares')) and finite(shares)
                        and abs(fill['shares'] - shares) <= 1e-6
                        and finite(fill.get('net_proceeds_usd'))
                        and finite(fill.get('exit_fee_usd')) and fill['exit_fee_usd'] >= 0
                        and finite(fill.get('gross_proceeds_usd'))
                        and abs(fill['gross_proceeds_usd'] - fill['exit_fee_usd'] - fill['net_proceeds_usd']) <= 1e-6
                        and finite(cost) and cost > 0):
                    reason.append('TP_FULL_FILL_ECONOMICS_UNPROVEN')
                if not reason:
                    tp_pnl = fill['net_proceeds_usd'] - cost
                    if tp_pnl / cost + 1e-7 < int(name[2:]) / 100:
                        reason.append('TP_RETURN_BELOW_TARGET')
            if reason:
                status, pnl = 'UNRESOLVED_TP_EVIDENCE', None
            elif recorded_tp:
                status, pnl = 'CLOSED_TP_VALIDATED', tp_pnl
            elif official:
                status, pnl = 'CLOSED_OFFICIAL_FALLBACK', hold_pnl
            else:
                status, pnl = 'PENDING_OFFICIAL', None
            rows.append(dict(opportunity_id=oid, lane=name, status=status,
                             pnl_usd=pnl, reasons=reason, official_hold_pnl_usd=hold_pnl,
                             legacy_tp_pnl_usd=tp.get('realized_pnl_usd'),
                             historical_entry_execution='NOT_REVERIFIED_FROM_RAW_BOOK'))
    summaries = {}
    for lane in ('TP25', 'TP50', 'TP90'):
        group = [r for r in rows if r['lane'] == lane]
        values = [r['pnl_usd'] for r in group if r['pnl_usd'] is not None]
        unresolved = sum(r['status'] == 'UNRESOLVED_TP_EVIDENCE' for r in group)
        pending = sum(r['status'] == 'PENDING_OFFICIAL' for r in group)
        summaries[lane] = dict(entries=len(group), closed=len(values), pending=pending,
                               unresolved=unresolved, known_closed_pnl_usd=sum(values),
                               complete_cohort_pnl_usd=sum(values) if not pending and not unresolved else None,
                               known_closed_pnl_without_largest_win_usd=sum(values)-max([0]+values),
                               profit_proven=False)
    return dict(schema_version='exact_boundary_exit_accounting_audit_v2', as_of_utc=as_of,
                source_updated_at_utc=state.get('updated_at_utc'),
                interpretation='Historical audit; lanes are alternatives; unresolved exits are not silently replaced.',
                safety=dict(paper_only=True, source_state_modified=False, orders_sent=False),
                summaries=summaries, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raw = args.bundle.read_bytes()
    bundle = json.loads(raw)
    source = bundle['outputs/exact_bucket_boundary_remaining_heat_v1/state.json']
    report = reconcile(source['content'], datetime.now(timezone.utc).isoformat())
    report['source_state_sha256'] = source['sha256']
    report['local_bundle_sha256'] = hashlib.sha256(raw).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report['summaries'], indent=2))


if __name__ == '__main__':
    main()
