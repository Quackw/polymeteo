"""Pure selection, public-depth execution scenarios and token cashflow accounting.

No exchange client, signing, account or notification capability. Each portfolio
is an alternative experiment. A public book does not prove an actual fill.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING
import json
import math
import re
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import fingerprint, number, utc


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def policy_check(p):
    require(p.get('schema_version') == 'free_paper_strategies_policy_v2', 'policy_schema')
    require(p.get('shadow_only') is True and all(p.get(k) is False for k in
        ['live_trading_allowed', 'decision_influence', 'paid_api_allowed']), 'research_only_required')
    require(p['models'] == ['free_v2', 'current_model'] and p['strategies'] == ['exact_yes', 'adjacent_basket'], 'cohorts_changed')
    require(0 < p['visible_depth_fraction'] <= 1 and 0 < p['paper_budget_usd_per_attempt'] <= 10, 'invalid_execution_policy')
    require(1 <= p['minimum_decision_latency_seconds'] < p['maximum_attempt_delay_seconds'] <= 120, 'invalid_latency_policy')
    require(p.get('finite_contract_scope') == 'all_canonical_finite_intervals', 'finite_contract_scope_changed')
    require(p['max_http_total_bytes'] >= p['max_http_response_bytes']+1 > 1, 'invalid_response_budget')


HKO_HOSTS = {'www.hko.gov.hk', 'www.weather.gov.hk', 'hko.gov.hk', 'weather.gov.hk'}


def hko_rule_url(description, local_date):
    """Recognize only the observed official Daily Extract rule, never an airport."""
    require(isinstance(description, str), 'primary_hko_rule_missing')
    date = datetime.fromisoformat(local_date)
    month = ('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec').split()[date.month-1]
    day = f"{date.day} {month} '{date.year%100:02d}"
    opening = ('This market will resolve to the temperature range that contains the highest temperature '
        'recorded by the Hong Kong Observatory in degrees Celsius on '+day+'.')
    normalized = ' '.join(description.split())
    require(normalized.startswith(opening), 'primary_hko_station_or_date_rule_mismatch')
    require('The resolution source for this market will be information from the Hong Kong Observatory, specifically the '
        '"Absolute Daily Max (deg. C)"' in normalized and '"Daily Extract"' in normalized, 'primary_hko_daily_extract_rule_missing')
    require(not re.search(r'\b(airport|VHHH)\b', normalized, re.I), 'primary_hko_airport_conflict')
    urls = list(dict.fromkeys(re.findall(r'https?://[^\s<>"\)]+', description)))
    require(len(urls) == 1, 'primary_hko_ambiguous_rule_urls')
    url = urls[0].rstrip('.,;')
    parsed = urlparse(url)
    require(parsed.scheme == 'https' and parsed.hostname in HKO_HOSTS
        and parsed.path == '/en/cis/climat.htm' and not parsed.query and not parsed.fragment
        and not parsed.username and not parsed.password and parsed.port in {None,443}, 'primary_hko_daily_extract_url_invalid')
    return url


def phase(event, now, p):
    local = now.astimezone(ZoneInfo(event['timezone']))
    lead = (datetime.fromisoformat(event['local_date']).date()-local.date()).days
    require(0 <= lead <= 2, 'outside_local_day_window')
    return 'day_ahead_'+str(lead) if lead else f'same_day_{local.hour//p["phase_hours"]*p["phase_hours"]:02d}'


def source_role(gamma, event):
    """Classify the declared primary source. Never promote a mentioned fallback."""
    require(gamma.get('slug') == event['event_slug'] and gamma.get('eventDate') == event['local_date'], 'event_day_or_slug_mismatch')
    require(gamma.get('active') is True and gamma.get('closed') is False and gamma.get('archived') is False, 'event_not_open')
    url = gamma.get('resolutionSource') or ''
    source_location = 'resolutionSource'
    if event['station'] == 'HKO':
        declared = hko_rule_url(gamma.get('description'), event['local_date'])
        if url:
            require(url == declared, 'primary_hko_conflicting_resolution_source')
        else:
            url = declared
            source_location = 'description_daily_extract_v1'
    parsed = urlparse(url); station = event['station']
    host = (parsed.hostname or '').lower()
    if host in {'www.weather.gov', 'weather.gov'} and parsed.path.rstrip('/') == '/wrh/timeseries':
        require(parse_qs(parsed.query).get('site', [''])[0].upper() == station, 'primary_noaa_station_mismatch')
        family = 'noaa_wrh_primary'
    elif host in {'www.wunderground.com', 'wunderground.com'}:
        require('/'+station.lower()+'/' in parsed.path.lower()+'/', 'primary_wu_station_mismatch')
        family = 'wu_history_primary'
    elif host in HKO_HOSTS:
        require(station == 'HKO', 'primary_hko_station_mismatch')
        family = 'hko_primary'
    else:
        raise ValueError('primary_resolution_source_unmapped')
    require(gamma.get('description'), 'resolution_rule_text_missing')
    return dict(primary_source_family=family, primary_source_url=url,
        primary_source_location=source_location, full_event_rule_sha256=fingerprint(gamma['description']),
        full_event_rule=gamma['description'], station_alignment='DECLARED_PRIMARY_STATION_MATCH',
        observation_floor_applied=False, calibration_status='UNVALIDATED_FOR_DECLARED_PRIMARY_SOURCE')


def array(value):
    return json.loads(value) if isinstance(value, str) else value


def market_for(contract, gamma):
    matches = [m for m in gamma.get('markets', []) if m.get('conditionId') == contract['condition_id']]
    require(len(matches) == 1, 'condition_missing_or_ambiguous')
    m = matches[0]
    tokens, names = array(m.get('clobTokenIds')), array(m.get('outcomes'))
    require(isinstance(tokens, list) and len(tokens) == 2 and isinstance(names, list) and len(names) == 2, 'outcome_schema')
    mapping = dict(zip([str(n).upper() for n in names], map(str, tokens)))
    require(set(mapping) == {'YES', 'NO'} and mapping['YES'] == contract['token_id'], 'yes_token_binding_mismatch')
    require(m.get('slug') == contract['quote'].get('market_slug'), 'market_slug_mismatch')
    require(all(m.get(k) is True for k in ['active', 'acceptingOrders', 'enableOrderBook'])
        and m.get('closed') is False and m.get('archived') is False, 'market_not_open')
    require(m.get('description') and m.get('question'), 'market_rule_missing')
    require(m.get('feesEnabled') in [True, False] and isinstance(m.get('feesEnabled'), bool), 'fee_status_unknown')
    fee = m.get('feeSchedule') or {}
    if m['feesEnabled']:
        rate = number(fee.get('rate'))
        require(0 <= rate <= .2 and fee.get('exponent') == 1 and fee.get('takerOnly') is True, 'unsupported_fee_curve')
    else:
        rate = 0.
        require(fee.get('rate') in {None, 0, 0.0}, 'fee_disabled_but_nonzero')
    minimum, tick = number(m['orderMinSize']), number(m['orderPriceMinTickSize'])
    require(0 < minimum <= 100 and tick in {.1, .01, .001, .0001}, 'minimum_or_tick_invalid')
    return dict(condition_id=m['conditionId'], token_id=contract['token_id'], market_slug=m['slug'],
        description=m['description'], question=m['question'], primary_market_source=m.get('resolutionSource'),
        fee_rate=rate, fees_enabled=m['feesEnabled'], fee_exponent=1, minimum_shares=minimum, tick_size=tick,
        market_rule_sha256=fingerprint([m['question'], m['description'], m.get('resolutionSource')]),
        metadata_sha256=fingerprint(m))


def fee_upper(shares, price, rate):
    # Public aggregated depth hides individual matches and their rounding.
    # This is a conservative level-based estimate, not an observed fee receipt.
    amount = Decimal(str(shares))*Decimal(str(rate))*Decimal(str(price))*(1-Decimal(str(price)))
    return float(amount.quantize(Decimal('.00001'), rounding=ROUND_CEILING))


def levels(values, ascending=True):
    require(isinstance(values, list) and len(values) <= 3000, 'book_depth_schema')
    result = [(number(x['price']), number(x['size'])) for x in values]
    require(all(0 < a < 1 and b > 0 for a,b in result), 'invalid_book_level')
    require(len({a for a,_ in result}) == len(result), 'duplicate_book_price')
    return sorted(result, reverse=not ascending)


def finite_ladder(event, gamma):
    """Validate the entire canonical YES partition before selecting any bucket."""
    require(event['contract_context']['market_unit'] in {'C','F'}, 'market_unit_unknown')
    yes = [c for c in event['contracts'] if c['side'] == 'YES']
    require(yes and len({c['token_id'] for c in yes}) == len(yes)
        and len({c['condition_id'] for c in yes}) == len(yes), 'ladder_duplicate_token_or_condition')
    ordered = sorted(yes, key=lambda c: -math.inf if c['interval_c']['low'] is None else number(c['interval_c']['low']))
    require(ordered[0]['interval_c']['low'] is None and ordered[-1]['interval_c']['high'] is None, 'ladder_tails_missing')
    for i, contract in enumerate(ordered):
        interval = contract['interval_c']
        low = -math.inf if interval['low'] is None else number(interval['low'])
        high = math.inf if interval['high'] is None else number(interval['high'])
        require(low < high, 'ladder_invalid_interval')
        if i:
            previous = ordered[i-1]['interval_c']['high']
            require(previous is not None and interval['low'] is not None
                and abs(number(previous)-low) <= 1e-8, 'ladder_gap_or_overlap')
        matches = [m for m in gamma.get('markets', []) if m.get('conditionId') == contract['condition_id']]
        require(len(matches) == 1, 'ladder_condition_missing_or_ambiguous')
        m = matches[0]
        names, tokens = array(m.get('outcomes')), array(m.get('clobTokenIds'))
        require(isinstance(names,list) and isinstance(tokens,list) and len(names)==len(tokens)==2
            and len(set(tokens))==2 and set(str(n).upper() for n in names)=={'YES','NO'}, 'ladder_outcome_binding_invalid')
        require(str(tokens[[str(n).upper() for n in names].index('YES')]) == contract['token_id']
            and m.get('slug') == contract['quote']['market_slug'], 'ladder_token_or_slug_mismatch')
        if event['station'] == 'HKO':
            rule = hko_rule_url(m.get('description'), event['local_date'])
            require(not m.get('resolutionSource') or m['resolutionSource'] == rule, 'primary_hko_market_source_conflict')
            require(fingerprint(m['description']) == fingerprint(gamma['description']), 'primary_hko_market_rule_conflict')
    return [c for c in ordered if all(c['interval_c'][k] is not None for k in ['low','high'])]


def select(event, gamma, model, strategy, now, p):
    """Freeze one intent using only information available by decision time."""
    policy_check(p)
    require(model in p['models'] and strategy in p['strategies'], 'unknown_paper_cohort')
    require(event['station'] not in PAUSED_STATIONS, 'paused_station')
    require(event['status'] == 'forecast_probability_available', 'model_unavailable')
    role = source_role(gamma, event)
    distribution = [c['probabilities']['full'] if model == 'free_v2' else c['baseline_probability']
                    for c in event['contracts'] if c['side'] == 'YES']
    require(distribution and all(0 <= number(v) <= 1 for v in distribution)
        and abs(sum(map(number, distribution))-1) < .0001, 'probability_distribution_incomplete_or_invalid')
    finite = finite_ladder(event, gamma)
    candidates, errors = [], []
    groups = [[c] for c in finite] if strategy == 'exact_yes' else [finite[i:i+2] for i in range(len(finite)-1)]
    for group in groups:
        try:
            if len(group) == 2:
                require(abs(number(group[0]['interval_c']['high'])-number(group[1]['interval_c']['low'])) < 1e-8, 'basket_not_adjacent')
            prepared = []
            for c in group:
                q = c['quote']; received = utc(q['received_at_utc'])
                require(0 <= (now-received).total_seconds() <= p['max_decision_quote_age_seconds'], 'decision_quote_stale_or_future')
                require(q['capture_generation_id'] == event['capture_generation_id'] and q['fetch_status'] == 'ok', 'quote_generation_or_status')
                metadata = market_for(c, gamma)
                probability = number(c['probabilities']['full'] if model == 'free_v2' else c['baseline_probability'])
                require(0 <= probability <= 1, 'probability_range')
                asks = levels(q['asks_top'])
                require(asks and abs(asks[0][0]-number(q['best_ask'])) < 1e-9, 'decision_ask_mismatch')
                if q.get('best_bid') is not None:
                    require(number(q['best_bid']) <= asks[0][0], 'crossed_decision_book')
                prepared.append(dict(contract=c, metadata=metadata, probability=probability, asks=asks))
            quantity = math.ceil(max(r['metadata']['minimum_shares'] for r in prepared)*100)/100
            legs = []
            for row in prepared:
                remaining = quantity; worst = None
                for price, size in row['asks']:
                    take = min(remaining, size*p['visible_depth_fraction']); remaining -= take
                    if take: worst = price
                    if remaining <= 1e-9: break
                require(remaining <= 1e-9 and worst is not None, 'decision_depth_insufficient')
                tick = row['metadata']['tick_size']
                limit = round((math.ceil((worst-1e-10)/tick)+p['slippage_ticks'])*tick, 6)
                require(0 < limit < 1, 'limit_outside_market')
                cost = quantity*limit; fee = fee_upper(quantity, limit, row['metadata']['fee_rate'])
                legs.append(dict(**row['metadata'], probability=row['probability'], requested_shares=quantity,
                    limit_price=limit, cash_reservation_usd=cost+fee,
                    expected_cash_fee_pnl_usd=row['probability']*quantity-cost-fee,
                    expected_share_fee_pnl_usd=row['probability']*(quantity-fee/limit)-cost,
                    interval_c=row['contract']['interval_c'], bucket_label=row['contract']['bucket_label']))
            reserve = sum(l['cash_reservation_usd'] for l in legs)
            expected = min(sum(l[k] for l in legs) for k in ['expected_cash_fee_pnl_usd','expected_share_fee_pnl_usd'])
            require(reserve <= p['paper_budget_usd_per_attempt']+1e-9, 'minimum_order_exceeds_budget')
            require(expected >= p['minimum_net_expected_pnl_usd'] and expected/reserve >= p['minimum_net_expected_return'], 'no_net_edge')
            candidates.append(dict(legs=legs, reservation_usd=reserve, expected_pnl_lower_scenario_usd=expected))
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(str(exc))
    base = dict(station=event['station'], local_date=event['local_date'], timezone=event['timezone'],
        event_slug=event['event_slug'], phase=phase(event, now, p), model=model, strategy=strategy,
        cohort=model+'/'+strategy, decision_at_utc=now.isoformat(), capture_generation_id=event['capture_generation_id'],
        source_role=role, decision_influence=False, actual_orders_sent=False, economic_eligible=False)
    if not candidates:
        return dict(base, status='NO_ENTRY', reasons=sorted(set(errors)) or ['no_finite_exact_contracts'], legs=[])
    winner = min(candidates, key=lambda c: (-c['expected_pnl_lower_scenario_usd'], [l['token_id'] for l in c['legs']]))
    return dict(base, **winner, status='INTENT_FROZEN', rejected_candidate_reasons=sorted(set(errors)))


def fill_leg(intent, leg, info, book, receipts, p):
    """One independently executable FOK leg; caller preserves all other legs."""
    result = dict(token_id=leg['token_id'], condition_id=leg['condition_id'], requested_shares=leg['requested_shares'],
        status='UNFILLED', shares=0., cost_usd=0., fee_upper_usd=0., fee_share_deduction=0., actual_fill=False, receipts=receipts)
    try:
        earliest = utc(intent['decision_at_utc'])+timedelta(seconds=p['minimum_decision_latency_seconds'])
        latest = utc(intent['decision_at_utc'])+timedelta(seconds=p['maximum_attempt_delay_seconds'])
        for receipt in receipts:
            require(earliest <= utc(receipt['request_started_at_utc']) <= utc(receipt['received_at_utc']) <= latest, 'post_decision_receipt_clock')
        require(info.get('c') == leg['condition_id'] and info.get('ao') is True, 'post_decision_market_closed_or_wrong')
        require(any(t.get('t') == leg['token_id'] and str(t.get('o')).lower() == 'yes' for t in info.get('t', [])), 'post_decision_token_mismatch')
        fee = info.get('fd') or {}
        if leg['fees_enabled']:
            require(fee.get('e') == 1 and fee.get('to') is True and abs(number(fee.get('r'))-leg['fee_rate']) < 1e-12, 'fee_changed_or_unproven')
        else:
            require(info.get('tbf') == 0 and fee.get('r') in {None,0,0.0}, 'fee_changed_or_unproven')
        require(book.get('asset_id') == leg['token_id'] and book.get('market') == leg['condition_id'], 'book_identity_mismatch')
        minimum, tick = number(book['min_order_size']), number(book['tick_size'])
        require(minimum == number(info['mos']) and tick == number(info['mts']), 'book_market_parameters_disagree')
        require(leg['requested_shares']+1e-9 >= minimum and abs(leg['limit_price']/tick-round(leg['limit_price']/tick)) < 1e-7, 'order_minimum_or_tick_changed')
        server_time = datetime.fromtimestamp(number(book['timestamp'])/1000, utc(intent['decision_at_utc']).tzinfo)
        age = (utc(receipts[-1]['received_at_utc'])-server_time).total_seconds()
        require(-2 <= age <= p['max_book_generation_age_seconds'], 'book_server_time_stale_or_future')
        asks = levels(book.get('asks')); bids = levels(book.get('bids'), False)
        require(asks and (not bids or bids[0][0] <= asks[0][0]), 'missing_or_crossed_book')
        remaining = leg['requested_shares']; used = []
        for price, size in asks:
            if price > leg['limit_price']+1e-10: break
            shares = min(remaining, size*p['visible_depth_fraction'])
            if shares:
                charge = fee_upper(shares, price, leg['fee_rate'])
                used.append(dict(price=price, shares=shares, cost_usd=price*shares, fee_upper_usd=charge, fee_shares=charge/price))
                remaining -= shares
            if remaining <= 1e-9: break
        require(remaining <= 1e-9, 'fok_visible_depth_unfilled')
        cost = sum(r['cost_usd'] for r in used); charge = sum(r['fee_upper_usd'] for r in used)
        require(cost+charge <= leg['cash_reservation_usd']+.0001, 'reservation_exceeded')
        result.update(status='SIMULATED_FOK_FILL', shares=leg['requested_shares'], cost_usd=cost, fee_upper_usd=charge,
            fee_share_deduction=sum(r['fee_shares'] for r in used), levels=used, book_hash=book.get('hash'), receipts=receipts,
            fee_convention_status='DUAL_SCENARIO_NOT_ACTUAL_FEE_RECEIPT')
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result['reason'] = str(exc)
    return result


def closeout(position, gamma, received_at):
    require(gamma.get('slug') == position['event_slug'], 'closeout_event_mismatch')
    filled = [r for r in position['fills'] if r['shares'] > 0]
    require(filled, 'no_position_to_close')
    receipts = []; cash_pnl = share_pnl = 0.
    for fill in filled:
        markets = [m for m in gamma.get('markets', []) if m.get('conditionId') == fill['condition_id']]
        require(len(markets) == 1, 'closeout_market_missing_or_duplicate')
        m = markets[0]
        require(m.get('closed') is True and str(m.get('umaResolutionStatus')).lower() == 'resolved', 'resolution_pending')
        tokens, prices = array(m.get('clobTokenIds')), array(m.get('outcomePrices'))
        require(len(tokens) == 2 and len(set(tokens)) == 2 and sorted(map(number, prices)) == [0.,1.], 'nonbinary_resolution')
        require(fill['token_id'] in tokens, 'closeout_token_mismatch')
        settled = utc(m.get('closedTime') or gamma.get('closedTime'))
        require(utc(position['attempt_completed_at_utc']) < settled <= utc(received_at), 'closeout_time_mismatch')
        y = number(prices[tokens.index(fill['token_id'])])
        cash_pnl += y*fill['shares']-fill['cost_usd']-fill['fee_upper_usd']
        share_pnl += y*(fill['shares']-fill['fee_share_deduction'])-fill['cost_usd']
        receipts.append(dict(token_id=fill['token_id'], payout=y, settled_at_utc=settled.isoformat(), market_sha256=fingerprint(m)))
    return dict(status='CLOSED_PAPER', cash_fee_pnl_usd=cash_pnl, share_fee_pnl_usd=share_pnl,
        lower_fee_scenario_pnl_usd=min(cash_pnl, share_pnl), token_outcomes=receipts,
        observed_at_utc=received_at, actual_profit=False, economic_eligible=False)
