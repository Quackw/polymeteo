# Weather Market Inertia Lane

Updated: 2026-06-23

This note defines the research lane for market-inertia weather trades. It is a
project anchor, not a live-trading permission.

## Core Idea

The lane looks for moments where the market is still priced for a weather
bucket that the current physical path is already rejecting.

The first concrete pattern is upper-NO mispricing:

- market keeps an upper bucket priced as likely;
- NO on that upper bucket is very cheap;
- thermal/weather evidence says the day has peaked, stalled, or no longer has a
  credible path into that bucket;
- truth later settles below the quoted upper bucket.

RKSI on 2026-06-08 is the motivating example: NO on bucket 24 was very cheap,
while the day settled at bucket 23.

## Where This Fits

This is a lane, not a replacement model.

- Weather/thermal models estimate the physical path.
- Weather-brain decides whether the target bucket is plausible, primary, runner,
  uncertain, or contradicted.
- Market-inertia logic decides whether the market price is stale enough to
  justify paper evidence.
- Go/no-go and risk layers decide whether evidence is mature enough for any
  review or promotion.

The lane should live next to weather-brain and thermal-core evidence, and report
into existing paper/closeout scoreboards. It should not bypass
`docs/WEATHER_BRAIN_FILTER_POLICY.md`.

## Initial Pattern: Upper-NO Peak/Stall Misprice

Candidate conditions:

- strategy family: `post_peak_upper_NO`, `pre_peak_stall_upper_NO`, or a
  related bucket-flip upper-NO pattern;
- side: `NO`;
- quoted strategy bucket is above the weather/thermal primary bucket;
- entry NO price is cheap enough to create convex payoff;
- quote is fresh and usable;
- bucket/truth identity is valid;
- no source block;
- no active P0/P1 weather-brain repair;
- timing state supports peak, stall, post-peak, or late failed continuation.

Useful diagnostic fields:

- `icao`;
- `local_date`;
- `strategy`;
- `side`;
- `strategy_bucket`;
- `weather_primary_bucket`;
- `runner_buckets`;
- `truth_bucket`;
- `entry_no_price`;
- `entry_yes_price`;
- `candidate_bucket_source`;
- `preflip_bucket_link_status`;
- `timing_state`;
- `source_state`;
- `paper_permission`;
- `paper_outcome`;
- `paper_pnl_usd`;
- `money_lane_scope`;
- `blocked_or_supported_reason`.

## Evidence Stages

Keep the stages separate.

1. `shadow_replay`
   - Include blocked/would-win and blocked/would-lose rows.
   - Goal: avoid hiding RKSI-like misses inside generic blockers.

2. `paper_research`
   - Fresh candidates with usable quotes and clean source state.
   - Still not money-lane.

3. `strict_review_only`
   - Only after enough closed evidence by class and city mix.
   - This is review only, not Telegram/live.

4. `money_lane_candidate`
   - Requires explicit future policy approval and separate risk review.

No direct promotion to Telegram, live, or risk-limit changes.

## Scoreboards To Add Later

The first implementation should be small and read-only:

- `weather_market_inertia_candidate_board`;
- `weather_market_inertia_evidence_journal`;
- `weather_market_inertia_closeout_board`;
- `weather_market_inertia_go_no_go_summary`.

Minimum summary metrics:

- total candidates;
- closed rows;
- wins/losses;
- PnL;
- win rate;
- average NO entry price;
- truth one-bucket-below rate;
- blocked/would-win count;
- blocked/would-lose count;
- top cities;
- top failure reasons;
- source/P0/P1 blocker counts.

## Operating Rule

Do not let this lane blur the existing accounting.

- Research-only wins stay research-only.
- Soft evidence stays soft.
- Money-lane counters stay separate.
- Telegram/live remain strict.

The lane succeeds only if it makes market/weather disagreement visible without
creating accidental promotion pressure.

## Work Plan

Phase 0: visibility only.

- Build `scripts/weather_market_inertia_candidate_board.py`.
- Read existing paper simulator rows and history.
- Surface cheap upper-NO rows where the market bucket sits above the
  weather/thermal primary bucket.
- Include both supported rows and blocked replays.
- Write JSON/MD/CSV only.

Phase 1: closeout accounting.

- Add a closeout board that scores the candidate journal.
- Keep blocked/would-win and blocked/would-lose separate from supported wins.
- Report city, strategy, and blocker concentration.

Phase 2: review gate.

- After 10 closed rows, review whether this is a real class.
- After 25 closed rows, inspect edge by city/regime.
- After 40 closed rows, discuss `strict_review_only`.

Anything beyond Phase 2 requires explicit operator approval.
