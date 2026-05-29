# Neighbor Bucket Flip Strategy

Status: research / paper only.

This strategy extends the thermal core with a local bucket ladder. It watches for a nearby false leader in the Polymarket bucket ladder, then records a paper YES entry on the thermal-core target bucket before the market fully reprices.

## Core Idea

The strategy is active when:

- the thermal core has a target actual/printed bucket;
- the next neighboring bucket is temporarily more expensive;
- the target bucket is still buyable;
- the neighbor lead is large enough to suggest a market misalignment;
- the setup is captured as paper evidence, not live trading.

Current first implementation:

- strategy: `neighbor_bucket_flip`
- side: `YES`
- target: actual/printed bucket
- false leader: upper adjacent bucket
- entry source: `printed_bucket_yes_entry_watch`
- evidence lane: `bucket_flip_exit_monitor`

## First Paper Rules

The first paper lane triggers only when:

- target YES price is between `0.01` and `0.65`;
- upper adjacent YES price is at least `0.30`;
- upper adjacent YES is at least `0.15` above target YES;
- upper label is exactly target bucket + 1.

Example shape:

```text
target bucket 36C YES = 0.28
upper neighbor 37C YES = 0.52
neighbor edge = 0.24
```

This creates a paper plan on `36C YES`, because the local ladder says the market may be leaning too hard into the adjacent false leader.

## What It Is Not

This is not a live strategy yet.

It does not buy every cheap bucket. It also does not replace `post_peak_upper_NO`. It is a separate evidence lane for cases like London, Madrid, Moscow, Munich, and Milan where the final move is a neighboring bucket flip.

## Promotion Path

Before micro-live, require:

- at least 20 closed paper cases;
- positive paper PnL after fees/slippage assumptions;
- no single-city outlier dominating the total PnL;
- source freshness and bucket-shape guard passing;
- separate stats by city, hour window, and target/false-leader direction.

Only after that should it move from `research` to `paper_candidate`, then to `$1` manual/micro-live review.
