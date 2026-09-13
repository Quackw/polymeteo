"""Local next-boundary Exact entry; consumes explicitly attested final receipts."""
from __future__ import annotations

from core.exact_boundary_final_probability_v2 import evaluate_probability, numeric
from work.build_polymeteo_exact_local_v1 import maximum_equal_shares


def evaluate_entry(receipt, candidate, *, decision_at_utc, budget_usd=5.0,
                   minimum_final_edge=.08, fee_rate=.05):
    """Weather chooses the next bucket; final probability alone prices that token.

    This function creates a decision record, not a durable position or an order.
    Fees are the frozen research contract assumption, not fetched exchange fees.
    """
    if not numeric(budget_usd) or budget_usd <= 0:
        raise ValueError('positive paper budget required')
    if not numeric(minimum_final_edge) or not 0 <= minimum_final_edge <= 1:
        raise ValueError('invalid final edge threshold')
    if not numeric(fee_rate) or not 0 <= fee_rate <= 1:
        raise ValueError('invalid fee assumption')
    probability = evaluate_probability(receipt, candidate, decision_at_utc=decision_at_utc)
    reasons = list(probability['reasons'])
    if not isinstance(candidate, dict):
        candidate = {}
    if candidate.get('selected_role') != 'higher_step_1_yes' or candidate.get('side') != 'YES':
        reasons.append('NEXT_EXACT_YES_IDENTITY_UNPROVEN')
    quote = candidate.get('quote') or {}
    if not isinstance(quote, dict):
        quote = {}
    minimum = quote.get('order_min_size')
    levels = quote.get('asks_top')
    valid_book = (quote.get('book_hash') and numeric(minimum) and minimum > 0
                  and quote.get('captured_at_utc') == candidate.get('quote_captured_at_utc')
                  and isinstance(levels, list) and bool(levels)
                  and all(isinstance(l, dict) and numeric(l.get('price')) and 0 < l['price'] < 1
                          and numeric(l.get('size')) and l['size'] > 0 for l in levels))
    fills, shares, all_in, edge = [], 0.0, None, None
    if not valid_book:
        reasons.append('ENTRY_BOOK_OR_MINIMUM_UNPROVEN')
    elif probability['final_probability'] is not None:
        shares, fills = maximum_equal_shares([{'quote': quote}], budget_usd, fee_rate)
        cost = sum(f['total_cost_usd'] for f in fills)
        if shares < minimum or cost > budget_usd + 1e-6:
            reasons.append('EXECUTABLE_MINIMUM_OR_BUDGET_FAILED')
        if shares > 0:
            all_in = cost / shares
            edge = probability['final_probability'] - all_in
        if edge is None or edge < minimum_final_edge:
            reasons.append('FINAL_MAXIMUM_EDGE_BELOW_FLOOR')
    return dict(status='ELIGIBLE_PAPER_CANDIDATE' if not reasons else 'OBSERVATION_ONLY',
                reasons=sorted(set(reasons)), token_id=candidate.get('token_id'),
                station=candidate.get('station'), local_date=candidate.get('local_date'),
                final_probability=probability['final_probability'],
                crossing_probability_used_for_entry=False,
                shares=shares, fills=fills, all_in_price=all_in, final_edge=edge,
                probability_evidence=probability, paper_only=True, orders_sent=False)
