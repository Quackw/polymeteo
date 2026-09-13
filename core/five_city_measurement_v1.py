"""Causal measurement helpers. Depth probes are independent, not positions or PnL."""
from datetime import datetime, timezone
import hashlib
import json
import math

STATIONS = ('WSSS', 'EFHK', 'EHAM', 'LTFM', 'HKO')

def encoded(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)

def digest(x):
    return hashlib.sha256(encoded(x).encode()).hexdigest()

def epoch(value):
    if value is None: return None
    try:
        if str(value).replace('.', '', 1).isdigit():
            n = float(value)
            return n / 1000 if n > 1e11 else n
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return d.timestamp() if d.tzinfo else None
    except (ValueError, TypeError, OverflowError): return None

def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def sample(row, report, timing):
    c = row.get('current') or {}; m = row.get('model_response') or {}
    ready = timing.get('verified_ready_at_utc'); received = c.get('received_at_utc')
    observed = c.get('observed_at_utc')
    key = digest([row['station'], observed, c.get('temperature_c'), c.get('raw_observation')]) if observed else None
    vectors = (m.get('probability_vectors') or {}).get('decayed_current_bias', {})
    reference = vectors.get('1.0') or []
    contracts = m.get('contracts') or []
    probabilities = {str(q['token_id']): p for q, p in zip(contracts, reference)}
    def delta(a, b):
        a, b = epoch(a), epoch(b)
        return a-b if a is not None and b is not None and a >= b else None
    return dict(station=row['station'], day=row['local_date'], event=row.get('event_slug'),
        observed=observed, received=received, ready=ready, observation_key=key,
        temperature_c=c.get('temperature_c'), model_status=m.get('status'), model_reason=m.get('reason'),
        observation_age_seconds=delta(report['generated_at_utc'], observed),
        receive_to_ready_seconds=delta(ready, received),
        provider_to_receive_seconds=delta(received, c.get('provider_received_at_utc')),
        high_water_c=(row.get('observation') or {}).get('sampled_high_water_c'),
        baseline_quotes=[{k:q.get(k) for k in ('token_id','best_bid','best_ask','received_at_utc','book_timestamp')} for q in m.get('quotes',[])],
        probabilities=probabilities, reference_scenario='decayed_current_bias_source_gap_1.0_UNVALIDATED',
        max_current_bias_effect_pp=max((abs(v) for v in (m.get('current_bias_effect_pp') or {}).get('1.0', [])), default=None),
        probability_change_pp=(row.get('changes_since_previous') or {}).get('probability_change_pp', {}).get('1.0'),
        attribution_to_weather_alone=False, pilot_identity=report['identity'])

def quote_reason(q, after, now, max_age=120):
    if not q: return 'QUOTE_MISSING'
    if q.get('fetch_status') != 'ok': return 'FETCH_NOT_OK'
    received, book, decision = epoch(q.get('received_at_utc')), epoch(q.get('book_timestamp')), epoch(after)
    if None in (received, book, decision): return 'CLOCK_MISSING'
    if received > now or book > received + 2: return 'FUTURE_CLOCK'
    if received <= decision or book <= decision: return 'BOOK_NOT_AFTER_DECISION'
    if now-received > max_age or now-book > max_age: return 'STALE_BOOK'
    if not finite(q.get('order_min_size')) or q['order_min_size'] <= 0: return 'MINIMUM_SIZE_UNKNOWN'
    if q.get('best_bid') is not None and q.get('best_ask') is not None and q['best_bid'] >= q['best_ask']:
        return 'CROSSED_BOOK'
    return None

def sweep(levels, amount, buy):
    """Buy amount dollars or sell amount shares against only supplied depth."""
    if not finite(amount) or amount <= 0: return None
    parsed=[]
    for row in levels or []:
        p, s = row.get('price'), row.get('size')
        if not finite(p) or not finite(s) or not 0 < p < 1 or s <= 0: return None
        parsed.append((p, s))
    if len({p for p,s in parsed}) != len(parsed): return None
    parsed.sort(reverse=not buy)
    left=amount; shares=0.; cash=0.
    for p,s in parsed:
        n=min(s, left/p if buy else left)
        shares+=n;cash+=n*p;left-=n*p if buy else n
        if left <= 1e-8: break
    return dict(shares=shares, cash=cash, vwap=cash/shares if shares else None,
                full=left <= 1e-8, unfilled=max(0.,left))

def probe(q, ready, now, budget=1.):
    reason=quote_reason(q,ready,now)
    if reason: return dict(status=reason)
    fill=sweep(q.get('asks_top'),budget,True)
    if not fill or not fill['full']: return dict(status='INSUFFICIENT_VISIBLE_ASK_DEPTH', partial=fill)
    if fill['shares'] < q['order_min_size']: return dict(status='BELOW_MINIMUM_SIZE', partial=fill)
    return dict(status='VISIBLE_DEPTH_ONLY', **fill, quote_received=q['received_at_utc'],
                book_timestamp=q['book_timestamp'], fees_verified=False, actual_fill_proven=False)

def exit_probe(q, entry, now):
    reason=quote_reason(q,entry['quote_received'],now)
    if reason: return dict(status=reason)
    result=sweep(q.get('bids_top'),entry['shares'],False)
    if not result or not result['full']: return dict(status='INSUFFICIENT_VISIBLE_BID_DEPTH', partial=result)
    if entry['shares'] < q['order_min_size']: return dict(status='BELOW_MINIMUM_SIZE')
    gross=result['cash']-entry['cash']
    return dict(status='VISIBLE_DEPTH_ONLY', **result, gross_change_usd=gross,
        maximum_total_cost_for_break_even_usd=gross if gross>0 else 0,
        net_pnl_usd=None, fees_verified=False, actual_fill_proven=False)

def stats(values):
    a=sorted(v for v in values if finite(v))
    return dict(n=len(a), median=a[len(a)//2] if a else None,
                p95=a[min(len(a)-1, math.ceil(.95*len(a))-1)] if a else None,
                maximum=max(a) if a else None)
