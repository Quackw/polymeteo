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

## Fresh Refresh - 2026-06-21 20:52Z

The same safety pattern still holds on the fresh VPS/runtime check.

Safety stayed closed:

- Live trading was not enabled.
- Risk limits were not changed.
- Orders were not placed.
- Telegram/live gates were not weakened.

Current fresh state:

- Server time checked: `2026-06-21T20:52Z`.
- Main bot process, paper outcome watcher, and
  `thermal_core_live_micro_runner.sh` were alive.
- `weather_brain_city_entry_timing_board` still showed `NZWN` in
  `entry_window`.
- Local time was `2026-06-22T08:48:46+12:00`.
- Timing recommendation was still `entry_window_open_if_core_ready`.
- `weather_brain_paper_outcome_watcher` showed `supported_pending_rows=0`.
- `weather_brain_go_no_go_control_board` stayed at
  `stage=collecting_supported_rows` and
  `go_no_go_verdict=wait_supported_rows`.
- `strict_paper_signal_candidates=0`.

Fresh blockers:

- Weather brain verdict: `brain_uncertain`.
- Weather trust verdict: `weather_context_watch`.
- Temperature core verdict: `watch`.
- Temperature gate confidence cap: `48`.
- Source clearance: `clear_to_watch`, not clear-to-trade.
- Source status notes included `source_status:warning`,
  `late_context_conflict_watch`, and `medium_source_grade_C_advisory`.
- Pre-flip alert was `pre_flip_strong`, but only as
  `strategy_entry_window_watch`.
- Strategy/core blockers stayed:
  `core_market_not_confirming_strategy` and `core_probability_too_low`.
- Strategy alignment rejected the current strategy bucket because it was not
  the weather brain primary or runner bucket.
- `core_vs_market_board` had matched quotes, but still showed no money-ready
  confirmation:
  - bucket `13`: core probability `0.350773`, market YES `0.555`,
    `market_richer_than_core`;
  - bucket `12`: core probability `0.240343`, market YES `0.13`,
    `core_probability_too_low`;
  - nearby buckets `11`, `14`, and `15` also stayed in
    `core_probability_too_low` or non-confirming context.
- Paper simulator rows for `NZWN` remained `paper_pending_truth` or historical
  replay context, not strict paper permission.

Fresh operator conclusion:

`NZWN` is not blocked by local time. It is blocked by brain uncertainty,
strategy-bucket mismatch, weak source context, and core/market non-confirmation.
The correct next action is quality analysis of the brain/source/market
agreement. Do not weaken paper, Telegram, live, or risk gates to force this row
through.
