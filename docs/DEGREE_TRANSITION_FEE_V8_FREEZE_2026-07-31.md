# Degree-transition fee v8 prospective freeze — 2026-07-31

## Purpose

This is the clean prospective paper cohort for the current degree-transition
adapter. It does not import or relabel the historical v7 cohort.

## Frozen identity

- Prospective start: `2026-07-31T21:01:53+00:00`
- Adapter SHA-256: `656dc9656c534d6a583b1e51f69cd623e11106d7a2f0a10660e0effee7f843a2`
- Contract SHA-256: `bfa20550dc7e8a2ec81fa5b6590381747cfaf2d6762ad4ffe5865f4637a`
- Prospective output: `outputs/degree_transition_fee_v8`
- Accounting output: `outputs/degree_transition_accounting_shadow_v6`
- Evidence gate: at least 20 new officially settled independent positions over
  at least 3 independent market dates.

## First verified production pass

At `2026-07-31T21:07:12+00:00` server 68 recorded:

- 12 open monetary paper positions and no duplicate active city/date;
- 12 complete entry passports;
- one exact adapter/contract bundle across all selected positions;
- four comparison tracks per city: current YES, current NO, +1 step YES and
  +2 steps YES;
- real captured bid/ask, depth, spread, quote age and estimated fees;
- 16 rejected decision snapshots retained as observations;
- one unavailable comparison (`KSFO` current NO, `missing_ask`) retained as an
  unavailable observation rather than synthesized;
- no orders, Telegram messages, live flags or risk-limit changes.

The first accounting census retained 1,600 observations. Reconciliation and
cohort audit passed with no errors or warnings. Financial claims remain blocked
because there were zero new official closes at freeze time.

## Settlement-path continuation check

At `2026-07-31T21:19:41+00:00` (already 2026-08-01 in Kyiv) the official
settlement refresher was run against the frozen cohort. Its health payload now
names the current cohort `degree_transition_v8` instead of the stale v7 label.
The check found all 12 positions structurally valid, with no invalid dates or
missing identities. All 12 were correctly classified as not yet eligible until
the next UTC day boundary, so no settlement was fabricated.

This was an accounting-report label correction only. The adapter hash, contract
hash, cutoff and selected positions did not change. The deployed settlement
refresher SHA-256 is
`7543b69c480a632810ebbdc4bcb17f86c7fed9ee5c56a9534b05e902e7909f3d`.

The next scheduled prospective pass at `2026-07-31T21:22:13+00:00` increased
the cohort to 14 unique city/date positions and retained 23 missed-entry
observations. Cohort audit remained `PASS`. It checked 15 complete passports:
13 ordinary positions have one selected-leg passport, while the single KLGA
`transition_pair` position has two immutable leg passports. Thus 15 passports
for 14 monetary positions is expected and does not represent a duplicate city
position. Every position retained all four comparison roles.

## Interpretation

The repair is deployed and the prospective evidence collection is running, but
the model-change gate is not complete. Do not change selection mechanics or add
blocking filters while collecting the 20/3 frozen cohort. Any code change that
alters the adapter or contract hash starts a new cohort; it must not be merged
into v8 history.
