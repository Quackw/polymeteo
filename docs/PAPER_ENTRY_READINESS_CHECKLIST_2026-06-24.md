# Paper Entry Readiness Checklist - 2026-06-24

Purpose: keep the paper-entry wait state measurable before any paper trade is
accepted as evidence. This is documentation only. It does not enable live,
change risk, place orders, or weaken Telegram/live gates.

## Current Truth

- VPS health is `ok`.
- Go/no-go is `wait_supported_rows` / `collecting_supported_rows`.
- Strict paper candidates are `0`.
- Money-lane supported closed rows are `0`.
- Trial-supported rows exist, but scored trial closeouts are `0`.
- Trial paper PnL is `0` after the extreme thermal-core price guard.
- Live flags changed: `False`.
- Risk limits changed: `False`.
- Real orders sent: `0`.

## A Paper Entry Is Ready Only When

All of these must be true at the same time:

- `strict_paper_signal_candidates > 0` or a money-lane supported paper row is
  present in the paper simulator.
- `money_lane_supported_pending_rows > 0` or
  `money_lane_supported_closed_rows > 0`.
- `go_no_go_verdict` has moved away from `wait_supported_rows` for a real
  supported-row reason, not because of a reporting alias.
- Pre-flip is active enough for the row: it is not blocked only by
  `signal_state_not_active`, `not_in_entry_window`, or
  `not_active_pre_flip_shape`.
- Core is ready enough for the row: it is not dominated by
  `strategy_core_not_ready`, `core_probability_too_low`,
  `candidate_core_not_ready`, or `core_market_not_confirming_strategy`.
- Bucket evidence is aligned enough for the strategy: the strategy bucket is
  primary/runner/candidate-aligned, not a material mismatch like the current
  `EHAM` and `LIMC` examples.
- Entry price is trusted: rows with
  `price_untrusted_reason=untrusted_extreme_thermal_core_strategy_price` do
  not count as scored paper evidence.
- Server health remains `ok`, with `stale_or_missing_files=[]`.
- Live/risk/order invariants remain closed:
  `live_flags_changed=False`, `risk_limits_changed=False`,
  `real_orders_sent=0`.

## Current Main Blockers

The latest server report shows the current money-lane actionable rows are still
blocked by a combination of:

- `strategy_core_not_ready`;
- `core_probability_too_low`;
- `signal_state_not_active`;
- `not_in_entry_window`;
- `fragile_weather_context`;
- `fallback_probability_surface`;
- `missing_candidate_bucket`;
- `core_market_not_confirming_strategy`.

This means the present state is a valid wait state, not proof that filters must
be loosened.

## What Not To Do

- Do not count trial-only rows as money-lane evidence.
- Do not count untrusted extreme-price rows as paper PnL.
- Do not force preheat rows into support.
- Do not treat `brain_uncertain` plus low core probability as a model-approved
  entry.
- Do not enable live, change risk, send Telegram alerts, or place orders from
  these diagnostics.

## Next Review Trigger

Review again when the server shows at least one of:

- `strict_paper_signal_candidates > 0`;
- `money_lane_supported_pending_rows > 0`;
- `money_lane_supported_closed_rows > 0`;
- current pre-flip blockers materially improve, especially
  `strategy_core_not_ready`, `core_probability_too_low`,
  `signal_state_not_active`, and `not_in_entry_window`;
- a current row has trusted price, active pre-flip, aligned bucket evidence,
  and no live/risk/order invariant changes.
