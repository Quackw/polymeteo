# Weather-first adaptive bridge v1 — 2026-08-18

## Purpose

This forward-only paper/shadow cohort closes the gap exposed by Manila 2026-08-18: the station-jump producer saw exact YES 28°C and YES 29°C, but fixed `$1` failed the five-share exchange minimum while cheap upper baskets remained executable.

The bridge enforces the order of decisions:

1. causal weather state selects the basket;
2. the order book determines whether `$1` or exactly the exchange minimum is required;
3. price never selects a farther basket merely because it is cheap.

## Frozen basket selection

- `HEATING_CONTINUES` during `BEFORE_EXPECTED_WINDOW` or `EXPECTED_PEAK_WINDOW` selects exactly `higher_step_1_yes`.
- `HEATING_LIMITED` during `EXPECTED_PEAK_WINDOW` or `AFTER_EXPECTED_WINDOW` selects exactly `current_yes`.
- `COOLING_STARTED` during `EXPECTED_PEAK_WINDOW` or `AFTER_EXPECTED_WINDOW` selects exactly `current_yes`.
- `current_no` and `higher_step_2_yes` are forbidden.
- One station/day creates at most one economic opportunity.

These are paper validation rules, not a promotion into Cycle 6 and not a claim of profitable probabilities.

## Frozen execution

- Start with `$1` when it meets `order_min_size`.
- Otherwise buy exactly the exchange minimum number of shares from the retained causal ask ladder.
- Reject missing/incomplete depth, a one-sided book, any non-sizing producer rejection, total cost above `$5.25`, or average entry above 80¢.
- The 80¢ ceiling is the mathematical boundary above which a +25% price target exceeds the contract maximum of $1; it is not fitted from outcomes.
- Fees are included. TP25/50/90 are alternative paper exits and official HOLD remains separate.

## Forward and accounting boundary

- Initialization baselines every existing station-jump observation ID; no historical paper entry or PnL is created.
- The cohort has a separate state, activation boundary and output directory.
- Economic dedup registers it as an optional alternative source. Cross-strategy PnL is forbidden.
- It is not a product PnL source and cannot influence decisions automatically.

## Safety

Paper/shadow only. No live trading, orders, monetary permission, risk changes or Telegram actions. The systemd unit has no network, a 4% CPU cap, 128 MiB memory cap and a private write namespace.

## Acceptance

Technical acceptance requires source/config identity, targeted behavior tests, no backfill, runtime canary success and zero external side effects. Trading review requires at least 20 independent official closes and positive official PnL without the largest winner. Profit is false by construction until a separate human promotion decision.
