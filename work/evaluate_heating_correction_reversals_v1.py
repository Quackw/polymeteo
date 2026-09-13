#!/usr/bin/env python3
"""Offline WU-only empirical correction and counterfactual reversal cost audit."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from work.build_historical_market_turns_v1 import usable_quote


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    with gzip.open(path, 'rt') as stream:
        return [json.loads(line) for line in stream]


def write_rows(path, rows):
    raw = ''.join(json.dumps(r, sort_keys=True, allow_nan=False) + '\n' for r in rows)
    path.write_bytes(gzip.compress(raw.encode(), mtime=0))


def clock(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(dt.tzinfo is not None, 'naive_clock')
    return dt


def validate_rows(rows, recipe):
    seen, labels = set(), {}
    for r in rows:
        require(r['case_id'] not in seen, 'duplicate_case')
        seen.add(r['case_id'])
        require(r['family'] == recipe['source_family'] and r['target_semantics'] == 'remaining_gain_same_WU_source', 'incompatible_target')
        y = r['target_minus_wu_high_c']
        require(math.isfinite(y) and y >= 0, 'negative_or_invalid_gain')
        require(clock(r['feature_cutoff_utc']) < clock(r['label_known_by_utc']), 'label_clock')
        v = r['vector']
        for field in ['local_hour', 'wu_cooling_from_high_water_c', 'wu_hours_since_high_water']:
            require(math.isfinite(v[field]) and v[field] >= 0, 'invalid_feature')
        require(v['local_hour'] < 24, 'invalid_hour')
        key = r['station'], r['target_date']
        require(key not in labels or abs(labels[key] - r['target_c']) < 1e-8, 'conflicting_day_label')
        labels[key] = r['target_c']
        require(abs(v['wu_high_water_c'] + y - r['target_c']) < 1e-8, 'gain_target_mismatch')


def keys(row, recipe):
    v = row['vector']
    h = int(v['local_hour'] // recipe['hour_bin_width'])
    cooling = sum(v['wu_cooling_from_high_water_c'] >= x for x in recipe['cooling_edges_c'])
    elapsed = sum(v['wu_hours_since_high_water'] >= x for x in recipe['hours_since_high_edges'])
    return str(h), f'{h}|{row["station"]}', f'{h}|{cooling}|{elapsed}', f'{h}|{cooling}|{elapsed}|{row["station"]}'


def fit(rows, recipe, last_date, available_by):
    selected = [r for r in rows if r['target_date'] <= last_date and clock(r['label_known_by_utc']) <= clock(available_by)]
    require(selected, 'empty_training')
    # One total vote per station-day-hour; archive cadence cannot manufacture support.
    counts = Counter((r['station'], r['target_date'], keys(r, recipe)[0]) for r in selected)
    groups = [defaultdict(Counter) for _ in range(4)]
    for r in selected:
        ks = keys(r, recipe)
        weight = 1 / counts[r['station'], r['target_date'], ks[0]]
        for group, key in zip(groups, ks):
            group[key][str(r['target_minus_wu_high_c'])] += weight
    return dict(groups=[dict(g) for g in groups], available_by=available_by, last_date=last_date,
                rows=len(selected), station_days=len({(r['station'], r['target_date']) for r in selected}),
                dates=len({r['target_date'] for r in selected}),
                training_case_ids=sorted(r['case_id'] for r in selected),
                shadow_only=True, decision_influence=False, promotion_allowed=False,
                family=recipe['source_family'], recipe=recipe)


def normalized(hist):
    total = sum(hist.values())
    require(total > 0, 'empty_histogram')
    return {float(k): v / total for k, v in hist.items()}


def shrink(hist, parent, strength):
    result = Counter({str(k): strength * v for k, v in parent.items()})
    result.update(hist)
    return normalized(result)


def predict(row, model):
    require(clock(row['feature_cutoff_utc']) >= clock(model['available_by']) and row['target_date'] > model['last_date'], 'future_training_leak')
    require(row['family'] == model['family'], 'prediction_source_mismatch')
    recipe = model['recipe']
    ks = keys(row, recipe)
    hists = [g.get(k, {}) for g, k in zip(model['groups'], ks)]
    # Explicit lack of hour support, never impute from a different horizon.
    require(hists[0], 'unsupported_hour')
    base = normalized(hists[0])
    strength = recipe['shrinkage_station_day_hours']
    city = shrink(hists[1], base, strength)
    state = shrink(hists[2], base, strength)
    candidate = shrink(hists[3], state, strength)
    return {'achieved_high': {0.: 1.}, 'hour': base, 'city_hour': city,
            'hour_cooling_elapsed': state, 'city_cooling_elapsed': candidate}


def quantile(pmf, q):
    cumulative = 0
    for value, probability in sorted(pmf.items()):
        cumulative += probability
        if cumulative >= q - 1e-12:
            return value
    return max(pmf)


def loss(pmf, target):
    mean = sum(v * p for v, p in pmf.items())
    med = quantile(pmf, .5)
    p = sum(p for v, p in pmf.items() if v >= 1 - 1e-8)
    upper = quantile(pmf, .9)
    residual = target - upper
    return dict(mean_gain_c=mean, median_gain_c=med, probability_gain_ge_1c=p, upper90_gain_c=upper,
                mean_absolute_error_c=abs(target-mean), median_absolute_error_c=abs(target-med),
                squared_error=(target-mean)**2, brier_ge_1c=(p-int(target >= 1-1e-8))**2,
                pinball90=max(.9*residual, -.1*residual), upper90_covered=int(target <= upper+1e-8))


METRICS = ['mean_absolute_error_c', 'median_absolute_error_c', 'squared_error', 'brier_ge_1c', 'pinball90', 'upper90_covered']


def summarize(predictions):
    # Equal station-day weight in evaluation, not equal snapshots.
    grouped = defaultdict(list)
    for row in predictions:
        grouped[row['station'], row['target_date']].append(row)
    if not grouped:
        return {'station_days': 0}
    names = list(predictions[0]['scores'])
    day_scores = {key: {name: {m: sum(r['scores'][name][m] for r in rs)/len(rs) for m in METRICS}
                        for name in names} for key, rs in grouped.items()}
    result = {name: {m: sum(d[name][m] for d in day_scores.values())/len(day_scores) for m in METRICS} for name in names}
    return dict(rows=len(predictions), station_days=len(grouped), dates=len({r['target_date'] for r in predictions}), scores=result)


def paired_date_bootstrap(predictions):
    dates = sorted({r['target_date'] for r in predictions})
    grouped = {d: [r for r in predictions if r['target_date'] == d] for d in dates}
    daily = {d: summarize(rs)['scores'] for d, rs in grouped.items()}
    rng = random.Random(20260908)
    values = []
    for _ in range(2000):
        drawn = rng.choices(dates, k=len(dates))
        values.append(sum(daily[d]['city_cooling_elapsed']['mean_absolute_error_c'] - daily[d]['city_hour']['mean_absolute_error_c'] for d in drawn)/len(drawn))
    values.sort()
    return dict(metric='date_equal_MAE_candidate_minus_city_hour', lower95=values[50], upper95=values[1949],
                development_diagnostic_only=True, dates=len(dates))


def fee(quantity, price, rate):
    require(quantity >= 0 and 0 < price < 1 and rate >= 0, 'fee_inputs')
    raw = quantity * rate * price * (1-price)
    return max(round(raw, 5), .00001) if raw > 0 else 0.


def fill(levels, quantity, buy, rate, adverse_ticks, tick):
    require(math.isfinite(quantity) and quantity > 0 and math.isfinite(tick) and 0 < tick < 1, 'fill_inputs')
    left, gross, fees = quantity, 0., 0.
    for level in sorted(levels, key=lambda r: float(r['price']), reverse=not buy):
        price, size = float(level['price']), float(level['size'])
        require(math.isfinite(price) and 0 < price < 1 and math.isfinite(size) and size >= 0, 'invalid_level')
        # Scenario worsens each matched level; depth remains an assumption under latency.
        price += (1 if buy else -1) * adverse_ticks * tick
        require(0 < price < 1, 'stress_price_outside_contract')
        take = min(left, size)
        gross += take * price
        fees += fee(take, price, rate)
        left -= take
        if left < 1e-9:
            break
    require(left < 1e-9, 'insufficient_depth')
    return dict(gross=gross, fees=fees, net=gross+fees if buy else gross-fees)


def terminal_comparison(quantity, exit_net, entry_net, probability_new, initial_cost=None):
    cash = exit_net - entry_net
    # Same starting old position; historical entry cost cancels in action differences.
    return dict(reversal_cash_change=cash,
                expected_switch_minus_hold=cash+quantity*(2*probability_new-1),
                expected_switch_minus_close=quantity*probability_new-entry_net,
                switch_minus_hold_if_new_wins=cash+quantity,
                switch_minus_hold_if_old_wins=cash-quantity,
                switch_terminal_pnl_if_new_wins=None if initial_cost is None else cash+quantity-initial_cost,
                switch_terminal_pnl_if_old_wins=None if initial_cost is None else cash-initial_cost,
                hold_terminal_pnl_if_new_wins=None if initial_cost is None else -initial_cost,
                hold_terminal_pnl_if_old_wins=None if initial_cost is None else quantity-initial_cost,
                close_pnl=None if initial_cost is None else exit_net-initial_cost)


def evaluate_market(history, recipe):
    receipts_path = history/'market_v2/archive_receipts.jsonl.gz'
    receipts = read_rows(receipts_path)
    wanted = read_rows(history/'market_v2/reversals.jsonl.gz')
    relevant = {r[k] for r in wanted for k in ['source_archive_before', 'source_archive_after']}
    snapshots = {}
    for receipt in receipts:
        sha = receipt['archive_sha256']
        if sha not in relevant:
            continue
        path = ROOT/receipt['archive_path']
        require(digest(path) == sha, 'archive_identity_changed')
        with gzip.open(path, 'rt') as stream:
            snapshot = json.load(stream)
        snapshots[sha] = (snapshot['generated_at_utc'], snapshot['capture_generation_id'],
                          {(e['event_slug'], q['condition_id'], q['side']): q for e in snapshot['events'] for q in (e.get('market_ladder') or [])})
    results, skipped = [], Counter()
    for row in wanted:
        if row['execution']['status'] != 'GROSS_BOOK_FEASIBLE_FEES_UNVERIFIED':
            skipped[row['execution']['status']] += 1
            continue
        at, generation, quotes = snapshots[row['source_archive_after']]
        old, new = row['direction'].split('_TO_')
        oq, nq = [quotes[row['event_slug'], row['condition_id'], side] for side in [old, new]]
        require(all(usable_quote(q, at, generation) for q in [oq, nq]), 'reversal_quote_regression')
        require(oq['token_id'] == row['execution']['exit_token'] and nq['token_id'] == row['execution']['entry_token'], 'reversal_token_mismatch')
        quantity = row['execution']['quantity']
        require(quantity >= max(float(oq['order_min_size']), float(nq['order_min_size'])), 'minimum_order')
        prior_at, prior_generation, prior_quotes = snapshots[row['source_archive_before']]
        initial = prior_quotes.get((row['event_slug'], row['condition_id'], old))
        initial_valid = bool(initial and usable_quote(initial, prior_at, prior_generation)
                             and initial['token_id'] == oq['token_id']
                             and initial.get('order_min_size') is not None and quantity >= float(initial['order_min_size']))
        p = row['probability_after'] if new == 'YES' else 1-row['probability_after']
        scenarios = []
        for rate in recipe['fee_rate_scenarios']:
            for ticks in recipe['adverse_ticks_per_leg_scenarios']:
                result = dict(assumed_fee_rate=rate, adverse_ticks_per_leg=ticks)
                try:
                    sell = fill(oq['bids_top'], quantity, False, rate, ticks, float(oq['min_tick']))
                    buy = fill(nq['asks_top'], quantity, True, rate, ticks, float(nq['min_tick']))
                    initial_fill, initial_reason = None, 'prior_quote_unavailable_stale_or_minimum'
                    if initial_valid:
                        try:
                            initial_fill = fill(initial['asks_top'], quantity, True, rate, ticks, float(initial['min_tick']))
                            initial_reason = 'counterfactual_prior_entry_filled'
                        except (ValueError, KeyError, TypeError) as exc:
                            initial_reason = str(exc)
                    result.update(status='SCENARIO_ONLY', exit=sell, entry=buy, initial_entry=initial_fill,
                                  initial_entry_status=initial_reason,
                                  assumed_new_probability=p,
                                  minimum_new_probability_to_beat_close=buy['net']/quantity,
                                  minimum_new_probability_to_beat_hold=(1-(sell['net']-buy['net'])/quantity)/2,
                                  comparison=terminal_comparison(quantity, sell['net'], buy['net'], p,
                                      initial_fill['net'] if initial_fill else None))
                except (ValueError, KeyError, TypeError) as exc:
                    result.update(status='SCENARIO_UNAVAILABLE', reason=str(exc))
                scenarios.append(result)
        results.append(dict(station=row['station'], local_date=row['local_date'], condition_id=row['condition_id'],
                            event_slug=row['event_slug'], direction=row['direction'], quantity=quantity,
                            source_archive_before=row['source_archive_before'], source_archive_after=row['source_archive_after'],
                            model_probability_causality='NOT_REAUDITED', scenarios=scenarios,
                            historical_fee_verified=False, actual_position_verified=False, realized_pnl=None,
                            settlement_verified=False, sequential_fill_guaranteed=False))
    summaries = []
    for rate in recipe['fee_rate_scenarios']:
        for ticks in recipe['adverse_ticks_per_leg_scenarios']:
            ss = [s for r in results for s in r['scenarios'] if s['assumed_fee_rate'] == rate and s['adverse_ticks_per_leg'] == ticks]
            good = [s for s in ss if s['status'] == 'SCENARIO_ONLY']
            summaries.append(dict(assumed_fee_rate=rate, adverse_ticks_per_leg=ticks, evaluable=len(good),
                unavailable=len(ss)-len(good), prior_entry_feasible=sum(s['initial_entry'] is not None for s in good),
                legacy_probability_favors_switch_over_close=sum(s['comparison']['expected_switch_minus_close'] > 0 for s in good),
                legacy_probability_favors_switch_over_hold=sum(s['comparison']['expected_switch_minus_hold'] > 0 for s in good),
                legacy_probability_favors_switch_over_both=sum(min(s['comparison']['expected_switch_minus_hold'], s['comparison']['expected_switch_minus_close']) > 0 for s in good)))
    return results, dict(total_reversal_markers=len(wanted), candidate_reversals=len(results), skipped=dict(skipped), scenarios=summaries,
                         actual_net_profit_verified=False, portfolio_returns_aggregated=False,
                         limitations=['fee rates and fee cash handling are assumptions, not historical attestations',
                                      'adverse tick scenarios are not latency or queue replay',
                                      'simultaneous and sequential fills not guaranteed',
                                      'overlapping markers are not independent trades',
                                      'legacy probabilities not calibrated or causally reaudited here',
                                      'settlement, actual original positions and transfer costs unavailable'])


def run(history, recipe_path, output):
    require(not output.exists(), 'output_exists')
    recipe = json.loads(recipe_path.read_text())
    require(recipe['shadow_only'] and not recipe['decision_influence'] and not recipe['promotion_allowed'], 'research_only')
    source = history/'weather_v1/causal_WU_cases.jsonl.gz'
    rows = read_rows(source)
    validate_rows(rows, recipe)
    output.mkdir(parents=True)
    predictions, folds = [], []
    for fold in recipe['folds']:
        model = fit(rows, recipe, fold['train_last_date'], fold['available_by'])
        rejected = Counter()
        part = []
        for row in rows:
            if not fold['test_first'] <= row['target_date'] <= fold['test_last']:
                continue
            try:
                distributions = predict(row, model)
            except ValueError as exc:
                rejected[str(exc)] += 1
                continue
            part.append(dict(case_id=row['case_id'], station=row['station'], target_date=row['target_date'],
                             local_hour=row['vector']['local_hour'], target_gain_c=row['target_minus_wu_high_c'],
                             fold=fold['name'], scores={name: loss(pmf, row['target_minus_wu_high_c']) for name, pmf in distributions.items()}))
        predictions.extend(part)
        folds.append(dict(name=fold['name'], training={k:model[k] for k in ['rows','dates','station_days','available_by','last_date']},
                          validation=summarize(part), rejected=dict(rejected),
                          by_hour={str(h): summarize([r for r in part if h <= r['local_hour'] < h+3]) for h in range(0,24,3)},
                          paired_date_bootstrap=paired_date_bootstrap(part) if part else None))
        (output/f'model_{fold["name"]}.json').write_text(json.dumps(model, sort_keys=True, indent=2)+'\n')
    final_model = fit(rows, recipe, recipe['final_train_last_date'], recipe['final_available_by'])
    (output/'candidate_model.json').write_text(json.dumps(final_model, sort_keys=True, indent=2)+'\n')
    market_rows, market_report = evaluate_market(history, recipe)
    write_rows(output/'weather_predictions.jsonl.gz', predictions)
    write_rows(output/'reversal_cost_scenarios.jsonl.gz', market_rows)
    report = dict(schema_version='heating_correction_reversal_evaluation_v1', weather_folds=folds,
                  final_model_training={k:final_model[k] for k in ['rows','dates','station_days','available_by','last_date']},
                  reversal_costs=market_report, development_diagnostic_only=True,
                  source_compatibility='WU observations to WU daily maximum only; no METAR transfer',
                  future_holdout_required=True, decision_influence=False, promotion_allowed=False,
                  inputs={str(p):digest(p) for p in [source, recipe_path, history/'market_v2/reversals.jsonl.gz', history/'market_v2/archive_receipts.jsonl.gz']},
                  code_sha256=digest(Path(__file__)))
    (output/'report.json').write_text(json.dumps(report, sort_keys=True, indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['final_model_training','reversal_costs']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--history', type=Path, required=True)
    parser.add_argument('--recipe', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.history, args.recipe, args.output)
