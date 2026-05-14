# Ladder Rules

Module: `trading/ladder_sizer.py`

Goal: convert bucket probabilities plus market prices into a shadow trade ladder.

## Inputs

- `bucket_probs`: model probabilities by temperature bucket.
- `market_prices`: YES market prices by bucket.
- params: edge threshold, bankroll, Kelly fraction, max legs, caps.

## Default Rules

- Minimum edge: 8 percentage points.
- Fractional Kelly: 25% of full Kelly.
- Max risk per leg: 3% bankroll.
- Max legs: 5.
- Minimum stake: 1 unit.

## Sides

YES leg:

- model probability > YES market price by at least threshold.
- `YES_ladder_hot` is a special shadow label from `forecast/no_avoid_engine_v2.py`: the observed max already touched the bucket and the market still prices it below the effective touched-bucket probability.
- `YES_next_bucket_breakout` is the adjacent-bucket version: the station/proxy is pressing or has just touched the next whole degree before the market fully reprices. Helsinki EFHK May 12 is the reference case: `15°C` looked settled, then a late `16°C` proxy print created a short micro-ladder window before the market caught up.
- If the touched bucket is not yet aligned with the settlement source, keep the candidate shadow/micro-only and carry a source-divergence warning.

NO leg:

- `1 - model_probability` > NO price by at least threshold.
- Equivalent: YES market is overpriced against our probability.
- NO legs are blocked on a bucket already touched by the observed max, because the model can be too cold during fast hot breakouts.

## Distribution Shape

- `narrow`: one bucket has at least 55% probability.
- `centered`: top 3 buckets have at least 72% combined probability.
- `wide`: uncertainty is broad.

## Current Status

Shadow-only. It produces research rows for replay and reports. It must not place orders.
