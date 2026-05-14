# Polymeteo 2.0 Strategy & Risk Layer

## Role

This layer is the shadow-mode Strategy & Risk Layer for Polymeteo 2.0.

It does not change live trading, order placement, sizing, thresholds, or
BUY/WAIT/NO strength. Its job is to measure whether the weather core and model
voices create usable edge against market prices, especially through
NO/avoid/anti-bad-YES filters.

## Phase Goals

- Close NO/avoid candidates against confirmed market/weather facts.
- Preserve NO/avoid candidates in an append-only shadow history before
  closeout/replay, so daily snapshot refreshes do not erase old signals.
- Build a realistic NO strategy replay with risk = 100 per candidate.
- Maintain a daily city radar and trust table.
- Measure anti-bad-YES / avoid usefulness.
- Continue Herbie T-window and regime-bias calibration.
- Produce a short morning report from machine-readable artifacts.

## Scope

Included:

- Shadow analytics for `NO_candidate_shadow`, `avoid_yes`, YES filters, and
  Herbie trust.
- Conditional PnL replay with a fixed risk unit of 100.
- City radar and trust-table updates.
- JSON/Markdown reports for nightly and morning review.

Excluded:

- Real Polymarket orders.
- Auto-sizing, auto-laddering, or execution changes.
- Primary weather-core rewrites.
- Live BUY/WAIT/NO promotion without a separate explicit task.

## Workstreams

### 1. NO/Avoid Closeout

Before closeout, every current risk-filter snapshot is merged into the
append-only candidate ledger:

- `data/polymeteo2_no_avoid_candidates.jsonl`

This ledger is the source of truth for historical NO/avoid candidates. The
latest risk-filter JSON remains a current view, not history.

For every `NO_candidate_shadow` and `avoid_yes`, match:

- final market settlement
- confirmed weather fact
- expiration/closeout timing

Required output layer: `no_avoid_closeout`.

Required fields:

- `no_outcome`: `NO_win_real`, `NO_lose`, or `NO_neutral`
- `avoid_effect`: `saved`, `neutral`, or `wrong`
- references to the matched market/weather facts

Acceptance target: at least 90% of historical NO/avoid candidates in the
configured lookback window have closeout fields populated when confirmed facts
exist.

### 2. Realistic NO Replay

For every closed NO candidate:

- determine usable entry price inside the configured entry window
- estimate feasible size/liquidity when market data allows it
- calculate PnL with risk = 100
- optionally apply simple TP/SL rules when quote history is available

Required output layer: `no_strategy_replay`.

Required aggregate views:

- total PnL
- win/loss/neutral counts
- by city
- by bucket
- by T-window
- by regime

The same input data must produce the same replay output.

### 3. City Radar And Trust Table

Each city receives:

- `city_status`: `search_yes`, `search_no`, `wait`, or `herbie_dangerous`
- `trust_level`: `high`, `medium`, or `low`
- short human-readable comment

Inputs:

- historical shadow NO/avoid PnL
- weather-core bias/MAE
- Herbie T-window/regime performance
- current market comparison after weather-core calculation

Required output: `city_radar_today` JSON/Markdown, used by the morning report.

### 4. Anti-Bad-YES / Avoid Filter

For historical `avoid_yes` rows, classify:

- `saved`: avoided a bad YES
- `neutral`: little/no practical effect
- `wrong`: blocked a good YES

Aggregate by:

- city
- T-window
- bucket type
- regime

If a slice has `saved` much greater than `wrong`, mark:

- `avoid_yes_confidence = high`

This can make the UI warning more visible, but it remains shadow-only.

### 5. Herbie T-Window + Regime Bias

For each `[city, T-window, regime]`:

- compute mean bias: Herbie minus fact
- compute MAE
- compute sample size

Classify:

- `bias_label`: `over`, `under`, `ok`, `unstable`
- `trust_use`: `full`, `use_with_bias_correction`, `reference_only`

Required output layer: `herbie_bias_matrix`.

Morning report should include clear patterns for at least a few active cities,
for example Madrid, Istanbul, Moscow.

### 6. Morning Report

The morning report must be generated from artifacts, without manual text
patches.

Required blocks:

- facts added/closed overnight
- NO/avoid candidates closed and their outcomes
- shadow NO PnL summary
- city radar changes
- anti-bad-YES performance
- Herbie trust/bias highlights
- blockers
- what remains shadow-only

Text summary should stay short enough for Telegram: about 15-20 lines.

## Execution Order

1. Merge current NO/avoid snapshot into the append-only candidate ledger.
2. Closeout NO/avoid candidates from that ledger.
3. Rebuild realistic NO replay and anti-bad-YES performance.
4. Update Herbie T-window/regime bias in parallel where data exists.
5. Rebuild city radar/trust table.
6. Generate morning report.
7. Run compile/tests/self-checks where practical.

## Safety Rule

Market price is never part of the weather core. Market data is only used after
the weather probability/risk context exists, for comparison and strategy
analysis.

## Temperature Trajectory Rule

This rule is mandatory for all NO/avoid and YES-ladder analysis. A bucket is not
judged only by forecast center or market price; it is judged by the observed
temperature path versus the remaining local-day heating window.

- Fast morning warming can justify a next-bucket watch or YES-ladder shadow row.
- Slow warming into midday makes the upper bucket dangerous.
- Two or three flat observations suggest the peak is near.
- After the peak, a falling temperature blocks the upper neighbor unless a fresh
  official observation prints that next degree.
- Stronger wind, clouds, or precipitation reduce heating and strengthen
  anti-upper-neighbor / avoid logic.
- Clear sun, weak wind, and early local time keep the next bucket alive.

Operationally: if the market pays for `T+1` but the station trajectory only
confirms `T`, the layer should prefer `avoid_yes` / `NO_candidate_shadow`. If
the station physically touches `T+1` before the market catches up, the layer can
emit a YES-ladder shadow candidate.
