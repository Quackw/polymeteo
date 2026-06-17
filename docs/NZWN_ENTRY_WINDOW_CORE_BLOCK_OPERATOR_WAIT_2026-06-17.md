# NZWN Entry Window Core Block Operator Wait - 2026-06-17

## Scope

This note records the current `NZWN` state after the VPS refresh around
2026-06-17 20:38Z.

## Safety

- Live trading was not enabled.
- Risk limits were not changed.
- Orders were not placed.
- Telegram/live gates were not weakened.

## Current State

- City: Wellington.
- Local date: `2026-06-18`.
- Entry timing state: `entry_window`.
- City timing status: `entry_window`.
- City timing recommendation: `entry_window_open_if_core_ready`.
- City timing TG allowed: `true`.
- Strict paper signal candidates: `0`.
- Go/no-go verdict: `wait_supported_rows`.
- Strict supported rows: `0`.
- Telegram watcher:
  - `selected=0`
  - `sent=0`
  - `failed=0`

## Why It Is Still Blocked

`NZWN` reached the local entry window, but it is not a paper/TG candidate.

Telegram blocker row:

- Row state: `blocked_pre_flip`.
- Primary next action: `raise core probability quality before TG; do not bridge thin probability blindly`.
- Blockers:
  - `signal_state_not_active`
  - `strategy_core_not_ready`
  - `core_market_not_confirming_strategy`
  - `core_probability_too_low`
  - `fragile_weather_context`

P2 money-quality row:

- Lead gap: `surface_too_broad`.
- Additional gap: `weather_variables_disagree_with_heating`.
- Candidate core probability: `0.234367`.
- Candidate market yes price: `0.58`.
- Surface width: `3`.
- Surface concentration: `surface_watchable`.
- Weather trust verdict: `fragile_heating_path_weather_risk`.
- Review alert candidate: `false`.
- Telegram alert candidate: `false`.

## Operator Conclusion

This is useful progress because the system reached an entry-window case and
still correctly refused paper/TG promotion.

The next required improvement is not a gate change. It is stronger core/market
confirmation and less fragile weather evidence. Keep the row review-only until
that evidence appears in a fresh board refresh.
