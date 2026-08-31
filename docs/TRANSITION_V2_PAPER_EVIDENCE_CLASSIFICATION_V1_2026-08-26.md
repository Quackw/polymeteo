# Transition V2 paper evidence classification V1

Boundary: `TRANSITION_V2_PAPER_EVIDENCE_CLASSIFICATION_V1_20260826T092000Z`

## Purpose

This is a reporting-only repair. It prevents executable historical paper TP
from being presented as strict proof of the current end-to-end technology when
the entry predates the lifecycle or the `$1 AND order_min_size` boundary.
Paper state, historical PnL, model, entry rules, TP and owners are unchanged.

## Evidence tiers

- `LEGACY_PARTIAL`: entry predates the exact-token lifecycle boundary. The
  first activation batch is marked `PRE_LIFECYCLE_ACTIVATION_BATCH`; a later
  close is marked `LIFECYCLE_START_GAP`.
- `LIFECYCLE_FORWARD_PRE_1USD`: entry follows lifecycle activation but predates
  `PAPER_ENTRY_MIN_1USD_V1_20260825T182959Z`.
- `STRICT_POST_BOUNDARY`: semantic exact-next proof is eligible; entry follows
  both boundaries; the `$1 AND order_min_size` marker and exact ask levels are
  preserved; exact bid exit evidence is complete; and the exact-token
  lifecycle journal proves no observation gap over 600 seconds.
- `POST_BOUNDARY_NEEDS_EVIDENCE`: a post-boundary TP is retained but cannot be
  promoted because one or more strict receipts are missing.

Strict rows are visible immediately, but the report keeps
`strict_profit_claim_allowed=false` until at least three strict TP exist.

The adjacent-degree semantic exclusion remains orthogonal. For example KSFO
is visible in the legacy execution total but remains ineligible for strategy
profit proof.

## Current read-only replay

The untouched Server68 state classifies as:

- legacy/partial TP: `6`, `+$28.54035196386`; without the largest:
  `+$10.000546667`;
- lifecycle-forward, pre-$1 TP: `3`, `+$2.60378`; without the largest:
  `+$1.31653`;
- strict post-boundary TP: `0`, `$0`;
- post-boundary TP needing evidence: `0`, `$0`;
- strict profit claim allowed: `false`.

The six legacy rows are KORD, KLAX, KSFO, CYYZ, MMMX and ZSPD. ZSPD is the
explicit lifecycle-start-gap case. The three lifecycle-forward pre-$1 rows are
ZBAA, VILK and SBGR.

## Forward evidence preservation

New bridge positions preserve `entry_ask_levels_used`,
`entry_safe_minimum_contract` and `venue_minimum_shares`. A new card with no
ask-level receipt fails closed as `FROZEN_EXECUTION_ASK_LEVELS_MISSING`.
Historical positions are not backfilled.

## Safety

- historical state rewritten: `false`;
- paper-state mutations from classification: `0`;
- live/order mutations: `0`;
- model, probabilities, exact-next selection, sizing arithmetic, TP, owner,
  risk and Telegram: unchanged.

## Installation proof

- focused tests: `54 passed`;
- full suite: `6230 passed`, `29 skipped`, `180` subtests;
- Server68 canary: success, new entries `0`, new TP `0`;
- owners/positions stayed `48/48`; state SHA-256 stayed
  `85109a4e4a54ac068d8c6e6db8128fdbbe2c988ececce6ed6a0df29ab3074c73`;
- runtime identity: `279/279 PROVEN`; canonical entrypoints:
  `128/128 MATCH`; failed units: `0`;
- backup:
  `/opt/weather-hunt/backups/paper-evidence-classification-v1-20260826T092000Z`.
